# PACOTE DE PREPARAÇÃO — AUTORREGENERAÇÃO SUPERVISIONADA CHARLES V3

**Status:** Preparação sem acesso ao repositório; implementação e testes pendentes.  
**Destino:** Máquina de casa (`~/charles-v3-nemotron`).  
**Modo:** MODO PREPARAÇÃO — apenas especificação, zero código.

---

## ARQUIVOS DESTE PACOTE

| Arquivo | Finalidade |
|---------|------------|
| **AUTORREGENERACAO-ESPECIFICACAO.md** | Especificação completa: escopo, fluxo/estados, segurança (SoD), isolamento, recuperação, contratos de dados, matrizes de desenvolvimento e processamento, auto-evolução, gate de produção, roteiro de chegada em casa, decisões pendentes. |
| **AUTORREGENERACAO-CENARIOS-DE-TESTE.md** | 15 cenários de teste detalhados (sucesso, recusa, expiração, duplicidade, concorrência, cancelamento, reinício, timeout, resultado desconhecido, recovery versões falhas, banco sem snapshot, auto-evolução bloqueada, cancelamento durante deploy, hash divergente, teste recovery pré-implantação). Todos marcados como TESTES PROPOSTOS. |
| **AUTORREGENERACAO-INTEGRACAO-POSTERIOR.md** | Checklist para o agente na máquina de casa: serviços/contratos a mapear, validações obrigatórias, ordem de integração em 8 fases, regras não negociáveis, entregáveis finais, comandos de início (somente leitura). |
| **ADENDO-DE-CORRECOES.md** | Correções que prevalecem sobre trechos conflitantes nos três documentos acima: inspeção somente leitura, autorização exclusiva do proprietário, sem retomada automática em recusa/expiração/cancelamento, política de parada segura durante deploy, separação de conceitos de recuperação, serialização de atualizações, testes obrigatórios, propostas técnicas mantidas como propostas, reutilização de código, separação acesso NVIDIA. Inclui 4 ajustes finais. |

---

## REGRAS DE PREVALÊNCIA

> **O ADENDO-DE-CORRECOES.md prevalece sobre quaisquer trechos conflitantes** nos outros três documentos.

Se houver divergência entre o adendo e os documentos principais, **vale o adendo**.

---

## O QUE ESTE PACOTE É

- Especificação implementável para comparação com o código existente no repositório doméstico.
- Base para o agente em casa planejar a integração fase a fase.
- Registro de decisões funcionais propostas (não aprovadas) e decisões técnicas a validar.

## O QUE ESTE PACOTE NÃO É

- **Não é código.** Não contém caminhos de arquivo confirmados, linhas de código existentes, classes reais.
- **Não autoriza implementação.** Nenhum commit, branch, deploy ou instalação deve ocorrer baseando-se apenas neste pacote.
- **Não contém testes executados.** Todos os cenários são TESTES PROPOSTOS.
- **Não substitui a inspeção do repositório real.** Decisões tecnológicas (isolamento, hash, deploy, ORM, assinaturas, tempos) dependem do que já existe em casa.

---

## COMO COMEÇAR EM CASA (Somente Leitura)

1. **Preserve o trabalho local:** `git status`, `git log --oneline -10`, anote branch, HEAD, processos rodando. **Não faça stash, não troque branch, não commit, não rode testes, não instale nada.**

2. **Confira o estado do repositório:** Leia `config.py`, `bootstrap.py`, `application/nemotron_manager.py`, pastas `auditoria/`, `approval/`, `auth/`, `deploy/`, `health/`, `persistence/`, `state/`, interface (Cabine, Missão, Oficina).

3. **Compare esta preparação com o real:**
   - Dependências de estabilização (Doc 1, seção 1.3) → existem? gaps?
   - Decisões técnicas a validar (Doc 1, seção 4.2; Doc 3, seção 3) → estado atual?
   - Contratos conceituais (Doc 1, seção 6) → mapeiam para schemas/classes existentes?
   - Matrizes (Doc 1, seções 7–8) → convergem com arquitetura real?
   - Interface existente → como estender sem quebrar?

4. **Produza relatório de diferenças:** `PREPARACAO-vs-REPOSITORIO.md` com itens já implementados, divergentes, faltantes, riscos.

5. **Obtenha autorização explícita** antes de qualquer alteração. Só então crie branch de trabalho e inicie fase a fase com testes.

---

## DECISÕES FUNCIONAIS PENDENTES (Para Validar Em Casa)

| Decisão | Proposta |
|---------|----------|
| Feature flag default produção | `auto_regeneration.enabled = false` |
| Auto-evolução do Charles | `self_evolution.enabled = false` inicialmente |
| Aprovação dupla auto-evolução | Dois usuários aprovam mesmo hash |
| Janela verificação padrão | 10 min |
| Max tentativas recovery | 3 |
| Notificação escalação | Interface toast + log |
| Retenção artefatos | 7 dias / 50 incidentes |
| Métricas saúde obrigatórias | Latência P99, taxa erro, throughput, filas, uptime |

> Decisões técnicas (isolamento, hash, deploy, RecoveryAgent, métricas, PIN, testes mistos, separação NVIDIA) ficam para validação no repositório.

---

## CONTATO

Este pacote foi preparado em MODO PREPARAÇÃO (sem acesso ao repositório).  
Dúvidas durante a integração: consulte a especificação e o adendo. Se não estiver coberto, **pare e pergunte** — não assuma.

---

**Preparação revisada para comparação com o repositório doméstico.  
Não autoriza implementação nem implantação.**