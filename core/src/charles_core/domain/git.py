"""Git na Cabine (V3, CAB-01/06, OFI-08): regras puras sobre diffs, caminhos e configuração.

Por que isto existe no domínio: o diff é texto do AGENTE (R4) e a worktree é do agente. Tudo que
o Core faz com ela precisa ser verificável sem rodar git: separar o diff em trechos, montar o patch
de um trecho só, validar caminhos e refs, e decidir se a configuração do repositório é segura para
o Core rodar git ali (um `.git/config` escrito pelo agente pode mandar o git executar comandos)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from .errors import ValidationFailedError

TRECHOS_MAX = 500  # um diff maior que isso é cortado (e avisado): a tela não precisa de mais
ARQUIVOS_MAX = 200
REF_CHECKPOINT = "refs/charles/checkpoints"

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_NOME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")

# Chaves de configuração que fazem o git executar algo ou ler outro arquivo de configuração.
# Comparadas em minúsculas (o git não diferencia maiúsculas no nome da seção e da chave).
_CONFIG_PERIGOSA = re.compile(
    r"^(?:core\.(?:fsmonitor|hookspath|sshcommand|pager|editor|askpass|gitproxy|alternaterefscommand)"
    r"|include\.|includeif\."
    r"|filter\.[^=]*\.(?:clean|smudge|process)"
    r"|diff\.[^=]*\.(?:command|textconv)|diff\.external"
    r"|merge\.[^=]*\.driver"
    r"|uploadpack\.|receive\.|credential\."
    r"|gpg\.|sequence\.editor|pager\.|alias\."
    r"|protocol\.|remote\.[^=]*\.(?:uploadpack|receivepack|vcs))"
)


@dataclass(frozen=True, slots=True)
class Trecho:
    """Um hunk do diff unificado. `id` muda se qualquer linha mudar: protege contra diff velho."""

    id: str
    cabecalho: str  # a linha "@@ -a,b +c,d @@ ..."
    linhas: tuple[str, ...]  # com o prefixo " ", "+", "-" ou "\\"
    inicio_antigo: int
    inicio_novo: int
    adicionadas: int
    removidas: int


@dataclass(frozen=True, slots=True)
class ArquivoDiff:
    caminho: str
    cabecalho: tuple[str, ...]  # "diff --git", "index", "---", "+++" e afins
    trechos: tuple[Trecho, ...]
    novo: bool = False
    apagado: bool = False
    binario: bool = False


@dataclass(frozen=True, slots=True)
class Diff:
    arquivos: tuple[ArquivoDiff, ...]
    cortado: bool = False

    def trecho(self, trecho_id: str) -> tuple[ArquivoDiff, Trecho] | None:
        for a in self.arquivos:
            for t in a.trechos:
                if t.id == trecho_id:
                    return a, t
        return None


def _id(caminho: str, cabecalho: str, linhas: list[str]) -> str:
    h = hashlib.sha256("\0".join([caminho, cabecalho, *linhas]).encode("utf-8", "surrogateescape"))
    return h.hexdigest()[:16]


def _caminho_do_cabecalho(linhas: list[str]) -> str:
    for linha in linhas:
        if linha.startswith("+++ b/"):
            return linha[6:]
    for linha in linhas:
        if linha.startswith("--- a/"):
            return linha[6:]
    primeira = linhas[0] if linhas else ""
    m = re.match(r"^diff --git a/(.+) b/(.+)$", primeira)
    return m.group(2) if m else primeira


def ler_diff(texto: str) -> Diff:
    """Separa a saída de `git diff` (sem cor, prefixos a/ e b/) em arquivos e trechos."""
    blocos: list[list[str]] = []
    for linha in texto.splitlines():
        if linha.startswith("diff --git "):
            blocos.append([linha])
        elif blocos:
            blocos[-1].append(linha)
    arquivos: list[ArquivoDiff] = []
    total = 0
    cortado = len(blocos) > ARQUIVOS_MAX
    for bloco in blocos[:ARQUIVOS_MAX]:
        cab: list[str] = []
        i = 0
        while i < len(bloco) and not bloco[i].startswith("@@"):
            cab.append(bloco[i])
            i += 1
        caminho = _caminho_do_cabecalho(cab)
        trechos: list[Trecho] = []
        while i < len(bloco):
            m = _HUNK.match(bloco[i])
            if not m:
                i += 1
                continue
            cabecalho, corpo = bloco[i], []
            i += 1
            while i < len(bloco) and not bloco[i].startswith("@@"):
                corpo.append(bloco[i])
                i += 1
            if total >= TRECHOS_MAX:
                cortado = True
                continue
            total += 1
            trechos.append(
                Trecho(
                    id=_id(caminho, cabecalho, corpo),
                    cabecalho=cabecalho,
                    linhas=tuple(corpo),
                    inicio_antigo=int(m.group(1)),
                    inicio_novo=int(m.group(3)),
                    adicionadas=sum(1 for c in corpo if c.startswith("+")),
                    removidas=sum(1 for c in corpo if c.startswith("-")),
                )
            )
        arquivos.append(
            ArquivoDiff(
                caminho=caminho,
                cabecalho=tuple(cab),
                trechos=tuple(trechos),
                novo=any(c.startswith("new file mode") for c in cab),
                apagado=any(c.startswith("deleted file mode") for c in cab),
                binario=any(c.startswith("Binary files ") or c == "GIT binary patch" for c in cab),
            )
        )
    return Diff(tuple(arquivos), cortado)


def patch_de_um_trecho(arquivo: ArquivoDiff, trecho: Trecho) -> str:
    """O patch com o cabeçalho do arquivo e só este trecho (para `git apply [--reverse]`)."""
    if arquivo.binario:
        raise ValidationFailedError("Arquivo binário: não dá para aceitar ou rejeitar por trecho.")
    return "\n".join([*arquivo.cabecalho, trecho.cabecalho, *trecho.linhas]) + "\n"


def validar_caminho_relativo(caminho: str) -> str:
    """Caminho DENTRO do repositório: sem absoluto, sem '..', sem começar com '-' (viraria opção)."""
    if not caminho or "\0" in caminho or "\n" in caminho or caminho.startswith(("-", "/")):
        raise ValidationFailedError("Caminho inválido.")
    partes = PurePosixPath(caminho).parts
    if any(p in ("..", ".git") for p in partes) or "\\" in caminho:
        raise ValidationFailedError("Caminho inválido.")
    return caminho


def ref_checkpoint(agente: str, numero: int) -> str:
    if not _NOME.fullmatch(agente) or numero < 1:
        raise ValidationFailedError("Checkpoint inválido.")
    return f"{REF_CHECKPOINT}/{agente}/{numero}"


@dataclass(frozen=True, slots=True)
class ArquivoStatus:
    indice: str  # 1º caractere do porcelain: o que está preparado (stage)
    worktree: str  # 2º caractere: o que mudou e não está preparado
    caminho: str


@dataclass(frozen=True, slots=True)
class Worktree:
    caminho: str
    head: str
    branch: str | None


@dataclass(frozen=True, slots=True)
class Commit:
    sha: str
    quando: int  # unix
    autor: str
    assunto: str


MENSAGEM_MAX = 2000
LOG_MAX = 200
_AUTOR = re.compile(r"^[^\n\0<>]{1,80}$")
_EMAIL = re.compile(r"^[^\s\0<>@]{1,64}@[^\s\0<>@]{1,190}$")


def ler_status(saida_z: str) -> list[ArquivoStatus]:
    """`git status --porcelain=v1 -z`: "XY caminho\\0" (renomeado traz o nome antigo depois)."""
    itens = saida_z.split("\0")
    saida: list[ArquivoStatus] = []
    i = 0
    while i < len(itens):
        item = itens[i]
        i += 1
        if len(item) < 4:
            continue
        x, y, caminho = item[0], item[1], item[3:]
        if x in "RC":
            i += 1  # pula o nome de origem
        saida.append(ArquivoStatus(x, y, caminho))
    return saida[:ARQUIVOS_MAX]


def ler_worktrees(porcelain: str) -> list[Worktree]:
    saida: list[Worktree] = []
    for bloco in porcelain.strip().split("\n\n"):
        campos = dict([*linha.split(" ", 1), ""][:2] for linha in bloco.splitlines() if linha)
        if "worktree" in campos:
            branch = campos.get("branch", "").removeprefix("refs/heads/") or None
            saida.append(Worktree(campos["worktree"], campos.get("HEAD", "")[:40], branch))
    return saida


def ler_log(saida: str) -> list[Commit]:
    commits = []
    for linha in saida.splitlines():
        partes = linha.split("\0")
        if len(partes) == 4 and partes[1].isdigit():
            commits.append(Commit(partes[0][:40], int(partes[1]), partes[2][:80], partes[3][:200]))
    return commits[:LOG_MAX]


def validar_commit(mensagem: str, autor: str, email: str) -> str:
    msg = mensagem.replace("\r\n", "\n").strip()
    if not msg or len(msg) > MENSAGEM_MAX or "\0" in msg or len(msg.split("\n", 1)[0]) > 200:
        raise ValidationFailedError("Mensagem de commit: de 1 a 2000 caracteres, primeira linha até 200.")
    if not _AUTOR.fullmatch(autor) or not _EMAIL.fullmatch(email):
        raise ValidationFailedError("Autor do commit inválido ([agentes] git_autor no core.toml).")
    return msg


def config_perigosa(linhas: list[str]) -> list[str]:
    """Das linhas de `git config --list` (chave=valor), as chaves que deixariam o git executar algo.
    Falha fechada: qualquer uma faz o Core se recusar a rodar git naquele repositório."""
    achadas = []
    for linha in linhas:
        chave = linha.split("=", 1)[0].strip().lower()
        if chave and _CONFIG_PERIGOSA.match(chave):
            achadas.append(chave)
    return sorted(set(achadas))
