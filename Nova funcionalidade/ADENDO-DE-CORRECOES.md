# ADENDO DE CORREÇÕES — PREPARAÇÃO AUTORREGENERAÇÃO CHARLES V3

**Este adendo prevalece sobre trechos conflitantes nos três documentos entregues.**  
**Status mantido:** Preparação sem acesso ao repositório; implementação e testes pendentes.

---

## 1. CHEGADA EM CASA — INSPEÇÃO SOMENTE LEITURA
**Documento 1, Seção 11 (Roteiro de Chegada)**  
- Remover: `git stash`, troca de branch, commits, execução de testes, instalações automáticas.  
- Substituir por: `git status`, `git log`, leitura de arquivos, conferência de processos rodando, preservação integral do trabalho local, **autorização explícita antes de qualquer alteração**.

## 2. AUTORIZAÇÃO DE IMPLANTACÃO — SOMENTE USUÁRIO PROPRIETÁRIO
**Documento 1, Seções 3.1, 3.2, 10.1, 10.2; Documento 3, Seção 5**  
- O agente **não concede** sua própria autorização.  
- Aprovação = usuário humano autenticado (PIN/sessão) confirmando **hash exato testado**.  
- Qualquer texto que sugira auto-aprovação do agente está revogado.

## 3. RECUSA, EXPIRAÇÃO E CANCELAMENTO — SEM RETOMADA AUTOMÁTICA
**Documento 1, Seção 2.4 (tabela Pausar/Cancelar/Reiniciar); Documento 2, Cenários 2, 3, 6, 7, 13**  
- Recusa → incidente **não** volta para `corrigindo` automaticamente.  
- Expiração → **não** dispara nova tentativa.  
- Cancelamento → **não** retoma, **não** apaga evidências, **não** autoriza nova correção.  
- Reinício exige **reconciliação explícita** do estado persistido antes de qualquer ação.

## 4. CANCELAMENTO DURANTE IMPLANTACÃO — POLÍTICA DE PARADA SEGURA
**Documento 1, Seção 2.4 (linha APLICAÇÃO), Seção 10.1; Documento 2, Cenário 13**  
- Registrar pedido de cancelamento na auditoria.  
- Seguir política de parada segura ou recuperação (não ignorar, não prometer interrupção imediata de operação indivisível).  
- **Validação e consumo da autorização ocorrem ANTES da aplicação** (hash, expiração, escopo, sessão).  
- Não abandonar estado parcial por expiração: deploy atômico ou rollback completo.

## 5. RECUPERAÇÃO — SEPARAR CONCEITOS; SEM GARANTIAS DE PRESERVAÇÃO
**Documento 1, Seção 5.1 (Matriz de Cenários); Documento 2, Cenários 10, 11, 15**  
- **Três estados distintos:**  
  (a) Serviço recuperado (rodando)  
  (b) Atualização revertida (código/banco)  
  (c) Incidente resolvido (causa raiz tratada)  
- Não exigir recuperação automática de efeitos irreversíveis.  
- Restauração de banco **exige** avaliação de perda de dados posteriores e autorização compatível.  
- Não garantir preservação de gravações posteriores ao ponto de restauração.

## 6. SERIALIZAÇÃO DE ATUALIZAÇÕES — REVALIDAR VERSÃO-BASE; IDENTIFICAR OPERAÇÕES
**Documento 1, Seções 7.1, 8; Documento 3, Seção 4**  
- Atualizações da mesma instalação: **serializadas** (lock por instalação/componente).  
- Revalidar **versão-base** antes de cada nova operação (não confiar apenas no hash do artefato).  
- Identificar operações separadamente dos hashes dos artefatos (ID de operação ≠ hash de versão).

## 7. TESTES OBRIGATÓRIOS — PULADO IMPEDE APROVAÇÃO; CONFLITO HABILITAÇÃO RESOLVIDO
**Documento 1, Seções 1.3, 10.2, 11.5; Documento 3, Seções 4, 5**  
- Teste obrigatório **pulado = reprovação da entrega** (não "skip" silencioso).  
- Corrigir: identificadores ausentes, referências de seções cruzadas.  
- **Conflito resolvido:**  
  - `auto_regeneration.enabled = false` em produção (default).  
  - `auto_regeneration.test_mode = true` em staging/ci **apenas** para rodar suíte de validação (cenários Doc 2).  
  - Habilitação em produção **somente após** suíte completa verde + autorização.  
  - Não "habilitar para testar" em produção.

## 8. PROPOSTAS TÉCNICAS — MANTÊ-LAS COMO PROPOSTAS; REUTILIZAR CÓDIGO; SEPARAR ACESSO NVIDIA
**Documento 1 (todo), Documento 3, Seções 1, 3**  
- Caminhos, entidades, tecnologias (gVisor, Firecracker, Alembic, ORM, Ed25519, timeouts), recursos, assinaturas, tempos: **continuam como propostas a validar no repositório**.  
- **Reutilizar código encontrado em casa** — não introduzir duplicatas.  
- **Separar claramente:**  
  - Acesso autorizado à NVIDIA NIM (credenciais gerenciadas, escopo restrito, auditoria).  
  - Execução de código não confiável (ambiente isolado, sem credenciais, sem rede produção).  
- Não misturar os dois contextos em nenhum componente.

---

## AJUSTES FINAIS ADICIONAIS

### A. O proprietário pode revisar e aprovar
- A autorização de implantação em produção é **exclusiva do usuário proprietário** (humano autenticado).
- O agente executa, valida, prepara, apresenta — **não decide** pela implantação.
- Qualquer fluxo que remova o humano do gate de aprovação está incorreto.

### B. Recuperação não garante reversão completa de todos os efeitos
- Rollback de código ≠ rollback de banco ≠ reversão de efeitos externos.
- Cada tipo de efeito tem sua própria política de recuperação (automática, manual, impossível).
- Documentar claramente o que **não** é revertido em cada cenário.

### C. Atualizações exigem bloqueio exclusivo por instalação
- Uma instalação = um lock exclusivo para atualizações.
- Operações concorrentes na mesma instalação: fila serializada.
- Revalidação da versão-base antes de cada nova operação (não assumir que o hash do artefato garante consistência do estado alvo).

### D. test_mode é proposta; não substitui isolamento real
- `auto_regeneration.test_mode = true` apenas habilita execução da suíte de validação em staging/ci.
- **Não** relaxa requisitos de isolamento (container/VM, rede mockada, zero secrets).
- **Não** habilita autorregeneração em produção.
- Isolamento real é pré-requisito para qualquer execução, inclusive testes.

---

**Preparação revisada para comparação com o repositório doméstico.  
Não autoriza implementação nem implantação.**