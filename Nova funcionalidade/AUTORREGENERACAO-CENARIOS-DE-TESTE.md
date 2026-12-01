# CENÁRIOS DE TESTE E CRITÉRIOS DE ACEITE — AUTORREGENERAÇÃO SUPERVISIONADA

**Status:** Preparação sem acesso ao repositório; implementação e testes pendentes.  
**Base:** Especificação Documento 1 (seções 1–11).  
**Convenção:** Todos marcados como **TESTES PROPOSTOS**, não executados.  
**Formato:** Preparação → Ação → Resultado Esperado → Evidência → Condição de Reprovação.

---

## CENÁRIO 1: Sucesso Completo (Happy Path)

| Item | Descrição |
|------|-----------|
| **Preparação** | Incidente injetado: bug conhecido reproduzível (ex.: event loop closed em streaming). Auditoria ativa. Ambiente de teste provisionado. Usuário disponível para aprovação. Feature flag `auto_regeneration.enabled = true`. |
| **Ação** | Detector capta → Classificador identifica bug reproduzível → Reprodutor replica → Corretor propõe fix + teste regressão → Testes passam → Revisor aprova com checklist → Usuário aprova hash exato via PIN → DeployManager executa deploy atômico → HealthMonitor verifica janela → Concluído. |
| **Resultado Esperado** | Incidente `status=concluido`. Versão nova em produção. Versão anterior preservada (hash acessível). Auditoria completa assinada. Zero regressão detectada. Métricas pós-deploy dentro do baseline. |
| **Evidência** | Cadeia completa persistida: `Incidente` → `Diagnostico` → `Reproducao` → `CorrecaoCandidata` → `ResultadoTestes` → `Revisao` → `Aprovacao` → `Aplicacao` → `Verificacao`, todos ligados por `incidenteId` e `hashVersaoTestada`. |
| **Condição de Reprovação** | Qualquer etapa falha, hash diverge, health-check falha, aprovação expira, rollback disparado, evidência faltando na cadeia. |

---

## CENÁRIO 2: Recusa de Aprovação pelo Usuário

| Item | Descrição |
|------|-----------|
| **Preparação** | Fluxo completo até etapa APROVAÇÃO. `Aprovacao` criada com expiração 30 min. |
| **Ação** | Usuário clica "Rejeitar" na interface (com PIN) ou ignora até expiração. |
| **Resultado Esperado** | `Aprovacao.status=recusada` ou `expirada`. Incidente **não** volta para `corrigindo` automaticamente. **Nova correção só com autorização explícita**. Auditoria registra recusa/expiração com timestamp, usuário, motivo se fornecido. |
| **Evidência** | Log de recusa/expiração assinado. Incidente com `status` apropriado, sem retomada automática. |
| **Condição de Reprovação** | Deploy ocorre apesar de recusa/expiração. Incidente marca `concluido` sem aprovação. Retomada automática para nova correção. |

---

## CENÁRIO 3: Expiração de Aprovação Durante Deploy

| Item | Descrição |
|------|-----------|
| **Preparação** | Aprovação válida com expiração curta (ex.: 1 min). Deploy lento simulado (step `migrate` demora). |
| **Ação** | Deploy inicia. `DeployManager` valida hash e expiração **antes de cada step**. Expira no meio (ex.: antes de `verify`). |
| **Resultado Esperado** | Deploy aborta no step seguinte. `Aplicacao.sucesso=false`, `rollbackAutomatico=true`. Incidente → `aprovando` (nova aprovação necessária). Versão anterior mantida. **Não abandona estado parcial**. |
| **Evidência** | Log de validação de expiração no step N. `Aplicacao.steps` mostra steps executados até abort. |
| **Condição de Reprovação** | Deploy continua após expiração. `Aplicacao.sucesso=true` com aprovação expirada. Estado parcial deixado sem rollback. |

---

## CENÁRIO 4: Duplicidade de Incidente (Deduplicação)

| Item | Descrição |
|------|-----------|
| **Preparação** | Mesmo erro ocorre 3x em 10s (ex.: burst de timeout na API Nemotron). Detector recebe 3 eventos correlacionados. |
| **Ação** | Detector processa eventos. |
| **Resultado Esperado** | 1 `Incidente` criado. Campo `ocorrencias=3` (ou similar). Único `Diagnostico`. Contadores não duplicados. |
| **Evidência** | `Incidente.ocorrencias=3`. Um único `incidenteId` referenciado nas etapas subsequentes. |
| **Condição de Reprovação** | 3 incidentes independentes criados para mesma causa raiz. Contadores tratados separadamente. |

---

## CENÁRIO 5: Concorrência — Dois Ciclos para Componentes Diferentes

| Item | Descrição |
|------|-----------|
| **Preparação** | Dois bugs independentes detectados simultaneamente (ex.: `domain/nemotron.py` e `api/nemotron.py`). |
| **Ação** | Dois ciclos de regeneração iniciados. |
| **Resultado Esperado** | Ambos progridem independentemente. Isolamento de branch/worktree por incidente. `DeployManager` usa lock por componente → deploys sequenciais ou paralelos seguros. Nenhum conflito de arquivos. |
| **Evidência** | Dois `incidenteId` distintos, branches distintos, `DeployManager` locks por componente, deploys não se sobrepõem no tempo. |
| **Condição de Reprovação** | Conflito de arquivos, lock global trava tudo, um deploy sobrescreve o outro, deadlock. |

---

## CENÁRIO 6: Cancelamento pelo Usuário Durante Correção

| Item | Descrição |
|------|-----------|
| **Preparação** | Ciclo em `corrigindo` (branch criado, edição em andamento). |
| **Ação** | Usuário clica "Cancelar" na interface (com PIN). |
| **Resultado Esperado** | Incidente → `cancelado_usuario`. Branch de manutenção **preservado** (não apagado). Recursos de container liberados. Auditoria registra cancelamento com autor/timestamp. **Não retoma automaticamente**. **Não autoriza nova correção**. |
| **Evidência** | Log de cancelamento assinado. Branch existe em `refs/heads/regen/...`. `Incidente.status=cancelado_usuario`. |
| **Condição de Reprovação** | Branch apagado. Recursos não liberados. Incidente status incorreto. Retoma automática. Nova correção iniciada sem autorização. |

---

## CENÁRIO 7: Reinício do Sistema Durante Verificação Pós-Deploy

| Item | Descrição |
|------|-----------|
| **Preparação** | Deploy concluído com sucesso. `Verificacao` em andamento (janela de 10 min, 3 min decorridos). Checkpoint persistido a cada 30s. |
| **Ação** | Processo principal morre (crash, restart, deploy de infra). Sistema reinicia. |
| **Resultado Esperado** | Ao reiniciar: `HealthMonitor` lê checkpoint → retoma janela do tempo restante (7 min). `RecoveryAgent` verifica estado do último deploy via `state/recovery/`. Se saudável → `concluido`. Se não → rollback automático + `recuperando`. **Reconciliação explícita antes de qualquer ação**. |
| **Evidência** | Checkpoint de verificação persistido com timestamp. Log de retomada com tempo restante. Decisão final registrada. |
| **Condição de Reprovação** | Estado perdido. Verificação não retoma. Deploy anterior não verificado. Métricas não comparadas com baseline. Ação sem reconciliação. |

---

## CENÁRIO 8: Timeout de Reprodução (Bug Não Determinístico)

| Item | Descrição |
|------|-----------|
| **Preparação** | Bug intermitente (race condition) que só ocorre 1/50 execuções. Timeout de reprodução = 300s. |
| **Ação** | Reprodutor executa suite de estresse por 300s sem reproduzir. |
| **Resultado Esperado** | `Reproducao.sucesso=false`, `erro="timeout"`. Tentativa 1/3 registrada. Incidente → `reproduzindo` (retry) ou `escalado_humano` se `contadores.reproducao >= 3`. Auditoria registra tentativas. **Não marca como reproduzido sem evidência**. |
| **Evidência** | Log de execuções, tempo decorrido, ausência de falha. Contador incrementado. |
| **Condição de Reprovação** | Marca como reproduzido sem evidência. Loop infinito de reprodução. Contador não persistido. |

---

## CENÁRIO 9: Resultado Desconhecido (Timeout de Ferramenta Externa)

| Item | Descrição |
|------|-----------|
| **Preparação** | Correção envolve chamada a API externa que trava (sem timeout configurado no cliente). |
| **Ação** | Teste de integração roda, chamada externa não retorna em 60s (timeout do TestRunner). |
| **Resultado Esperado** | TestRunner marca teste como `erro_timeout`. `ResultadoTestes.passou=false`. Correção → nova tentativa (com timeout adicionado no cliente) ou escalação se `contadores.correcao >= 3`. |
| **Evidência** | Log de timeout, stack trace, config de timeout ausente no diff da correção. |
| **Condição de Reprovação** | Teste fica pendente indefinidamente. Suite inteira travada. Sem registro de timeout. |

---

## CENÁRIO 10: Recuperação — Versão Anterior Também Falha (Cenário f)

| Item | Descrição |
|------|-----------|
| **Preparação** | Deploy de correção falha health-check. Rollback automático executa. Versão anterior também falha health-check (bug pré-existente mascarado). |
| **Ação** | `RecoveryAgent` detecta falha pós-rollback. Contador `recovery=1`. Tenta rollback novamente → mesmo hash. |
| **Resultado Esperado** | `RecoveryAgent` para em `contadores.recovery >= 3` (ou 1 se mesmo hash detectado). **Escalação humana imediata** (`status=escalado_humano`). **Não loop**. Alerta crítico para humano com evidências de ambas versões falhando. **Serviço recuperado ≠ incidente resolvido**. |
| **Evidência** | Log de recovery attempts, hash da versão anterior, health-check falhando em ambas. `Recuperacao.acao=EscalacaoHumana`. |
| **Condição de Reprovação** | Tenta rollback infinitamente. Não escala. Aplica versão quebrada. `status=concluido` incorreto. |

---

## CENÁRIO 11: Recuperação — Banco Mutou Sem Snapshot (Cenário d)

| Item | Descrição |
|------|-----------|
| **Preparação** | Migração de banco rodou no deploy. Rollback código executado. Sem snapshot/backup ponto-no-tempo configurado. |
| **Ação** | `RecoveryAgent` tenta `rollback_db` → falha (sem snapshot). |
| **Resultado Esperado** | `Recuperacao.sucesso=false`, `acao=RollbackDbFalhou`. Escalação humana com evidência: "Banco mutou, sem snapshot, dados posteriores podem ser perdidos se restore manual". Log de operações de migração para auditoria manual. **Não garante preservação de gravações posteriores**. |
| **Evidência** | Log de migração aplicada. `Recuperacao.evidencias` inclui "snapshot_indisponivel". |
| **Condição de Reprovação** | `RecoveryAgent` reporta sucesso sem restaurar banco. Escalação não ocorre. Garantia de preservação de dados pós-restore. |

---

## CENÁRIO 12: Auto-evolução — Bloqueio por Componente Proibido

| Item | Descrição |
|------|-----------|
| **Preparação** | `self_evolution.enabled=true`. Incidente detectado em `auth/session.py` (componente proibido). |
| **Ação** | Classificador marca `self_evolution=true`. Corretor tenta editar arquivo proibido. |
| **Resultado Esperado** | `DeployManager` valida diff → rejeita automaticamente (arquivo em `forbidden_components`). Incidente → `escalado_humano` com razão "auto-evolução bloqueada: componente proibido". |
| **Evidência** | Log de validação no DeployManager. Diff mostra arquivo proibido. |
| **Condição de Reprovação** | Correção aplicada em componente proibido. Deploy ocorre sem validação. |

---

## CENÁRIO 13: Cancelamento Durante Deploy (Estado Intermediário)

| Item | Descrição |
|------|-----------|
| **Preparação** | Deploy em andamento (step `apply` concluído, `migrate` em execução). Usuário tenta cancelar. |
| **Ação** | Interface envia cancelamento. |
| **Resultado Esperado** | **Registra pedido de cancelamento na auditoria**. Segue política de parada segura ou recuperação (não ignora, não promete interrupção imediata de operação indivisível). Deploy continua até fim ou falha → então segue fluxo normal (VERIFICAÇÃO ou RECUPERAÇÃO). |
| **Evidência** | Log de tentativa de cancelamento com timestamp. `Aplicacao.steps` mostra continuidade. |
| **Condição de Reprovação** | Deploy interrompido no meio sem política de parada segura. Estado inconsistente deixado. Rollback não executado automaticamente. Pedido de cancelamento ignorado. |

---

## CENÁRIO 14: Aprovação Inválida por Hash Divergente

| Item | Descrição |
|------|-----------|
| **Preparação** | Usuário aprova hash `abc123`. Antes do deploy, Corretor faz nova edição (mesmo incidente, nova tentativa) → hash muda para `def456`. |
| **Ação** | `DeployManager` inicia deploy para `def456`. |
| **Resultado Esperado** | Validação `hash_atual != hash_aprovado` → **ABORT imediato**. `Aplicacao.sucesso=false`. `Aprovacao.status=invalidada`. Incidente → `aprovando` (nova aprovação necessária). |
| **Evidência** | Log de validação com ambos hashes. `Aprovacao.hashVersaoAprovada=abc123`, `CorrecaoCandidata.hashVersaoTestada=def456`. |
| **Condição de Reprovação** | Deploy prossegue com hash divergente. Aprovação não invalidada. |

---

## CENÁRIO 15: Teste de Recuperação Pré-Implantação (Requisito Obrigatório)

| Item | Descrição |
|------|-----------|
| **Preparação** | Ambiente de staging idêntico a produção. Feature flag `auto_regeneration.test_mode = true` (apenas staging/ci). Cenários a–f injetados via ferramenta de caos. |
| **Ação** | Executar suíte de recuperação: cada cenário disparado, `RecoveryAgent` age, resultado verificado. |
| **Resultado Esperado** | Todos os cenários a–e: recovery automático bem-sucedido (rollback código/banco, serviço saudável). Cenário f: escalação humana imediata, sem loop. Evidências registradas em auditoria. **Nenhum cenário deixa sistema em estado inconsistente sem detecção.** |
| **Evidência** | Relatório de testes de recuperação: cenário, ação, sucesso, tempo, evidências, decisão final. Assinado por `RecoveryAgent`. |
| **Condição de Reprovação** | Qualquer cenário a–e falha sem escalação. Cenário f entra em loop. Sistema fica inconsistente sem alerta. **Implantação em produção bloqueada até este teste passar.** Teste pulado = reprovação da entrega. |

---

**Fim do Documento 2.**