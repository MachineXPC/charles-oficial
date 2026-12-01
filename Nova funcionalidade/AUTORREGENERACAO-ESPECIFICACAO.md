# ESPECIFICAÇÃO DA AUTORREGENERAÇÃO SUPERVISIONADA — CHARLES V3

**Status:** Preparação sem acesso ao repositório; implementação e testes pendentes.  
**Base:** Contexto Mestre Charles V3 (seções 1–16).  
**Objetivo:** Especificação implementável para integração no repositório doméstico.  
**Não contém:** Caminhos de arquivo confirmados, linhas de código existentes, decisões tecnológicas definitivas.

---

## 1. ESCOPO FUNCIONAL CONSOLIDADO

### 1.1 O que a autorregeneração FARÁ
- Detectar defeitos operacionais via eventos sanitizados da auditoria e métricas de saúde
- Classificar incidentes: **bug** (código), **configuração** (parâmetros/ambiente), **indisponibilidade** (dependência externa)
- Reproduzir o problema em ambiente isolado quando reproduzível
- Gerar correção candidata mínima (menor diff suficiente) com teste de regressão
- Executar bateria de testes: unidade, contrato, integração, segurança, concorrência, recuperação
- Submeter a revisão independente (autoria ≠ revisão; LLM + validadores estáticos)
- Solicitar aprovação do usuário **vinculada ao hash exato da versão testada**
- Aplicar versão autorizada com deploy atômico, preservação da versão anterior e health-check obrigatório
- Verificar saúde pós-deploy em janela de observação configurável
- Recuperar automaticamente em falhas conhecidas (rollback código/banco); escalar para humano em falhas desconhecidas
- Registrar todo o ciclo em auditoria sanitizada (sem segredos, assinada)

### 1.2 O que a autorregeneração NÃO FARÁ
- Autoalteração irrestrita em produção (feature flag `auto_regeneration.enabled = false` por padrão em produção — **proposta a validar**)
- Modificar próprios controles de autorização/aprovação para se auto-aprovar
- Acessar credenciais, segredos ou dados de produção no ambiente de manutenção
- Prometer reversão de operações irreversíveis (e-mail enviado, payment processado, webhook chamado, hardware acionado)
- Entrar em ciclos ilimitados de reparo malsucedido (parada após N falhas por contador persistido)
- Substituir decisão humana em aprovações sensíveis (escopo, segurança, dados)
- Implementar novas funcionalidades propostas sem aprovação de escopo separada (missão dedicada)
- Treinar/ajustar o modelo Nemotron (não é fine-tuning)

### 1.3 Dependências de estabilização (pré-requisitos — **verificar no repositório em casa**)
| Dependência | Critério de pronto | Onde confirmar |
|-------------|-------------------|----------------|
| Runtime estável (event loop, streaming, ferramentas) | Testes base verdes consistentemente | `tests/`, comando de teste |
| Gerente multiagente integrado (planejador→executor→revisor) | Missão completa passa por delegação, aprovação, consolidação | `application/nemotron_manager.py` |
| Auditoria sanitizada funcionando | Eventos de ferramenta, decisão, erro registrados sem segredos | `auditoria/` |
| Aprovação de ferramentas server-side validada | Identidade, sessão, escopo, aprovação, limites verificados | `approval/`, `auth/` |
| Persistência de estado (missões, tarefas, versões) | Checkpoint de cada etapa do ciclo de regeneração | `persistence/`, `state/` |
| Deploy atômico suportado | Rollback < tempo configurável | `deploy/`, `bootstrap.py` |
| Health-checks definidos | Métricas-chave coletadas | `monitoring/`, `health/` |

### 1.4 Separação de ambientes (matriz)

| Ambiente | Responsabilidade | Isolamento obrigatório | Acesso a produção |
|----------|------------------|------------------------|-------------------|
| **Desenvolvimento** | Autor da correção, testes unitários/contrato | Branch/worktree dedicado, allowlist de arquivos | **Nenhum** |
| **Teste/Validação** | Execução isolada da correção candidata | Container/VM efêmero, rede mockada, FS overlay, zero secrets | **Nenhum** |
| **Produção** | Apenas aplicação da versão **já aprovada e testada** | Deploy atômico, rollback imediato, health-check obrigatório, pausa de novas missões durante deploy | **Somente leitura para health-check** |

> **Regra:** Branch/worktree **não** é isolamento de segurança. O ambiente de teste deve impor limites de processo, rede, FS e tempo.

---

## 2. FLUXO E ESTADOS (AUTÔMATO COMPLETO)

### 2.1 Diagrama de estados

```
DETECÇÃO → CLASSIFICAÇÃO → REPRODUÇÃO → CORREÇÃO ISOLADA
    ↓                                           ↓
  (fim) ←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←←
    ↓
  TESTES → REVISÃO → APROVAÇÃO → APLICAÇÃO → VERIFICAÇÃO → RECUPERAÇÃO
    ↓         ↓           ↓           ↓            ↓            ↓
  (falha)  (falha)    (recusa)    (falha)      (falha)      (falha)
    ↓         ↓           ↓           ↓            ↓            ↓
  VOLTA   VOLTA      VOLTA      VOLTA        ROLLBACK    ESCALAÇÃO
  CORREÇÃO  REPROD.   REVISÃO    APROVAÇÃO    AUTO.       HUMANA
```

### 2.2 Tabela mestra de transições

| Etapa | Entrada principal | Saída principal | Próxima se sucesso | Próxima se falha | Responsável | Evidência obrigatória |
|-------|-------------------|-----------------|-------------------|------------------|-------------|----------------------|
| **DETECÇÃO** | Eventos auditoria, métricas | `IncidenteBruto` | CLASSIFICAÇÃO | ARQUIVADO / ESCALAÇÃO IMEDIATA | `DetectorIncidentes` (serviço passivo) | IDs de auditoria, hash contexto |
| **CLASSIFICAÇÃO** | `IncidenteBruto` | `IncidenteClassificado` (tipo, reproduzível, prioridade) | REPRODUÇÃO / CORREÇÃO DIRETA / ESCALAÇÃO | ARQUIVADO | `Classificador` (agente LLM + regras) | Regra aplicada, confiança, alternativas |
| **REPRODUÇÃO** | `IncidenteClassificado` (reproduzível=true) | `Reproducao` (sucesso, passos, logs, ambienteId) | CORREÇÃO ISOLADA | ESCALAÇÃO HUMANA / ARQUIVADO_NÃO_REPRODUZIVEL | `Reprodutor` (container efêmero) | Log completo, diff estado, hash ambiente |
| **CORREÇÃO ISOLADA** | `IncidenteClassificado` + `Reproducao` | `CorrecaoCandidata` (diff, testes regressão, hashVersaoTestada) | TESTES | REJEITADA_AUTOR | `Corretor` (LLM + ferramentas, sem produção) | Diff unificado, mapa arquivos, racional |
| **TESTES** | `CorrecaoCandidata` + suites | `ResultadoTestes` (passou, relatório, cobertura, hashVersaoTestada) | REVISÃO | CORREÇÃO ISOLADA (retry) / ESCALAÇÃO | `TestRunner` (orquestrador) | Relatório, cobertura vs baseline, hash exato |
| **REVISÃO** | `CorrecaoCandidata` + `ResultadoTestes` (passou) | `Revisao` (aprovada, riscos, checklist, revisorId ≠ autorId) | APROVAÇÃO | CORREÇÃO ISOLADA (feedback) / ESCALAÇÃO | `Revisor` (LLM independente + validadores) | Checklist preenchido, diff comentado, independência |
| **APROVAÇÃO** | `CorrecaoCandidata` + `ResultadoTestes` + `Revisao` (aprovada) | `Aprovacao` (hashVersaoAprovada, usuário, PIN, expiração, assinatura) | APLICAÇÃO | EXPIRADA / INVALIDADA (hash diverge) | `Aprovacao` (serviço server-side) | Log assinado, hash, identidade, escopo, timestamp |
| **APLICAÇÃO** | `Aprovacao` (válida) + `CorrecaoCandidata` (hash confere) | `Aplicacao` (sucesso, versaoAnteriorHash, versaoNovaHash, rollbackAutomatico) | VERIFICAÇÃO | ROLLBACK_AUTOMATICO / ESCALAÇÃO | `DeployManager` (atômico, steps) | Log cada step, diff, métricas pré/pós, timestamp |
| **VERIFICAÇÃO** | `Aplicacao` (sucesso) + health-checks | `Verificacao` (saudavel, métricas, anomalias) | CONCLUÍDO | ROLLBACK / MONITORAMENTO_ESTENDIDO | `HealthMonitor` (passivo, métricas reais) | Série temporal, comparação baseline |
| **RECUPERAÇÃO** | Falha em VERIFICAÇÃO ou APLICAÇÃO | `Recuperacao` (acao, sucesso, evidências) | CONCLUÍDO (se rollback ok) | ESCALAÇÃO HUMANA (se max tentativas) | `RecoveryAgent` (standalone, mínimo) | Log ações, estado antes/depois, decisão |

### 2.3 Contadores de parada (persistidos no incidente)

| Contador | Limite (**proposta a validar**) | Ação ao atingir |
|----------|--------------------------------|-----------------|
| Tentativas de reprodução | 3 | Escalação humana |
| Tentativas de correção (mesmo incidente) | 3 | Escalação humana |
| Tentativas de revisão (rejeições) | 2 | Escalação humana |
| Tentativas de deploy/rollback | 2 | Parada + escalação |
| Ciclos de recovery automático | 3 | **Parada definitiva + escalação humana** |

> **Nenhum ciclo ilimitado.** Todo contador incrementado e persistido antes da retry.

### 2.4 Comportamento em pausa, cancelamento e reinício

| Etapa | Pausar | Cancelar | Reiniciar (após crash/reinício) |
|-------|--------|----------|----------------------------------|
| DETECÇÃO | Buffer eventos | Marca `CANCELADO_USUARIO`; **não apaga evidências**; não retoma automaticamente | Reconcilia buffer desde checkpoint; reprocessa se idempotente |
| CLASSIFICAÇÃO | Aguarda input humano | Marca `CANCELADO_USUARIO`; preserva classificação parcial | Reconcilia: se classificação completa, avança; se incompleta, refaz |
| REPRODUÇÃO | Snapshot container | Marca `CANCELADO_USUARIO`; limpa recursos; **preserva logs/artefatos** | Reconcilia: se `Reproducao.sucesso` persistido, avança; se não, nova execução |
| CORREÇÃO | Salva branch | Marca `CANCELADO_USUARIO`; **preserva branch e diff**; não apaga | Reconcilia: se `CorrecaoCandidata` com hash persistido, valida e avança; se não, novo branch |
| TESTES | Para suites, salva progresso | Marca `CANCELADO_USUARIO`; preserva relatórios parciais | Reconcilia: re-executa suites não finalizadas; aproveita resultados completos |
| REVISÃO | Aguarda revisor humano | Marca `CANCELADO_USUARIO`; preserva checklist/comentários | Reconcilia: se `Revisao.aprovada` persistido, avança; se não, nova revisão |
| APROVAÇÃO | Não aplica (aguarda) | Invalida aprovação (marca `EXPIRADA`); **requer nova aprovação** | Reconcilia: se `Aprovacao` válida e não expirada, prossegue; se expirada/invalidada, nova solicitação |
| APLICAÇÃO | **Não pausável** (estado intermediário) | Antes de iniciar: invalida aprovação. Durante: registra pedido, segue política de parada segura ou recuperação | Reconcilia: verifica estado real (versão implantada, health-check). Se deploy completou → VERIFICAÇÃO. Se rollback completou → RECUPERAÇÃO. Se estado intermediário → rollback forçado + escalação |
| VERIFICAÇÃO | Estende janela | Força decisão manual (rollback ou confirmar); **não apaga métricas** | Reconcilia: retoma janela do checkpoint; compara métricas atuais com baseline |
| RECUPERAÇÃO | Não aplicável | Não aplicável | `RecoveryAgent` lê `state/recovery/<incidenteId>.json`; detecta ação prévia; evita repetição; escala se contador ≥ limite |

> **Princípio:** Cancelar **nunca** retoma automaticamente nem apaga evidências. Reiniciar **exige reconciliar** a operação anterior (ler estado persistido, decidir: avançar, refazer, escalar) antes de repeti-la.

---

## 3. SEGURANÇA E AUTORIZAÇÃO (MATRIZ SoD)

### 3.1 Separação de papéis (inalterável)

| Papel | Executor | Pode | **NÃO pode** |
|-------|----------|------|--------------|
| **Autor da correção** | Agente `Corretor` (LLM) | Ler código, propor diff, criar testes regressão | Acessar produção, aprovar, deployar, ver segredos |
| **Revisor** | Agente `Revisor` (LLM independente) + validadores estáticos | Analisar diff, riscos, contratos, segurança; vetar | Aprovar deploy, modificar código, acessar produção |
| **Aprovador** | **Usuário humano** (autenticado, PIN/sessão válida) | Autorizar deploy de **hash exato** testado | Modificar código, revisar, deployar |
| **Deploy Manager** | Serviço `DeployManager` (automatizado, server-side) | Executar steps atômicos, rollback, health-check | Decidir *o que* deployar, aprovar, revisar |
| **Recovery Agent** | Serviço `RecoveryAgent` (standalone, mínimo) | Executar rollback conhecido, escalar humano | Modificar código, aprovar nova versão |

> **Regra de ouro:** Ninguém que escreve/revisa o código pode aprovar o próprio deploy. Ninguém que aprova pode escrever/revisar. Deploy Manager só executa o já aprovado.

### 3.2 Aprovação vinculada à versão exata
- `Aprovacao.hashVersaoAprovada` = `CorrecaoCandidata.hashVersaoTestada` = hash do commit/tree aplicado
- Qualquer alteração no diff (mesmo whitespace) → **hash muda → aprovação invalidada automaticamente**
- Validação server-side no `DeployManager` **antes de cada step**: `if hash_atual != hash_aprovado: ABORT`

### 3.3 Proteção de segredos e dados
- Ambiente de correção/teste: **zero credenciais produção**. Usa fixtures, mocks, secrets falsos.
- Logs de auditoria: sanitizados na origem (PII, keys, tokens removidos antes de persistir).
- `IncidenteBruto.contextoSanitizado` nunca contém segredos.
- `RecoveryAgent` não herda credenciais do processo principal.

### 3.4 Impedimento de auto-ampliação de privilégios (validadores estáticos no DeployManager)
- `Corretor` não pode editar: `auth/*`, `approval/*`, `config/deploy*`, próprios prompts de sistema, lista de ferramentas permitidas.
- `Revisor` não pode editar: critérios de aprovação, políticas de segurança.
- **Validação automática no DeployManager:** diff toca `security/`, `auth/`, `approval/`, `deploy/` → **rejeita automaticamente**.

### 3.5 Tratamento de logs/arquivos como não confiáveis
- Qualquer arquivo lido durante reprodução/correção: validado (tamanho, tipo, path traversal).
- Logs de ferramentas externas: parseados com schema estrito, não `eval`/`exec`.
- Artefatos de teste: armazenados em storage isolado, TTL curto, sem execução.

---

## 4. ISOLAMENTO E LIMITES (NÍVEIS OBRIGATÓRIOS — **tecnologias a validar em casa**)

| Nível | Mecanismo (**proposta**) | O que impede |
|-------|--------------------------|--------------|
| **Código** | Branch/worktree dedicado, allowlist de arquivos por incidente | Edição fora do escopo |
| **Processo** | Container/VM efêmero (tecnologia a definir) | Acesso a host, outros containers, rede produção |
| **Rede** | Namespace isolado; egress apenas para registries de teste mockados | Calls a APIs reais, DBs, serviços externos |
| **FS** | OverlayFS read-only base + volume temporário scratch; symlinks resolvidos e validados | Path traversal, escrita fora do workspace, contaminação imagem base |
| **Credenciais** | Nenhum secret injetado; variáveis de ambiente sanitizadas | Vazamento de keys, tokens, senhas |
| **Tempo** | Timeout por etapa (configurável) | Travamento indefinido |
| **Concorrência** | Máx 1 ciclo por componente por vez; fila global com prioridade | Race conditions, deploy concorrente |
| **Chamadas externas** | Proxy de saída com allowlist; contadores por domínio; circuit breaker | Abuso de API, custos, DoS acidental |

### 4.1 Timeouts por etapa (**propostas a validar**)

| Etapa | Timeout padrão | Configurável via |
|-------|----------------|------------------|
| Detecção | 30s | `config.auto_regeneration.timeouts.detection` |
| Classificação | 60s | `config.auto_regeneration.timeouts.classification` |
| Reprodução | 300s | `config.auto_regeneration.timeouts.reproduction` |
| Correção | 600s | `config.auto_regeneration.timeouts.correction` |
| Testes | 900s | `config.auto_regeneration.timeouts.testing` |
| Revisão | 120s | `config.auto_regeneration.timeouts.review` |
| Aprovação | 300s (expiração) | `config.auto_regeneration.timeouts.approval` |
| Deploy | 120s | `config.auto_regeneration.timeouts.deploy` |
| Verificação | 600s (janela observação) | `config.auto_regeneration.timeouts.verification` |

### 4.2 Decisões técnicas a validar no repositório em casa
- [ ] Tecnologia de isolamento: gVisor vs Firecracker vs Docker hardened vs VM leve (já existe infra?)
- [ ] Formato do hash de versão: git commit SHA? Content-addressed tree hash? Como garantir imutabilidade?
- [ ] Deploy atômico: symlink swap? Blue/green? Transação DB? Como rollback de migração?
- [ ] `RecoveryAgent` standalone: linguagem (Go/Rust/Python vendored?), como invocado (systemd? supervisor? cron?)
- [ ] Feature flag: `auto_regeneration.enabled` default `false` em produção?
- [ ] Métricas de saúde: quais coletadas hoje? Prometheus? OpenTelemetry? Logs estruturados?
- [ ] PIN/sessão: fluxo atual de autenticação na API? Reutilizar ou estender?
- [ ] Testes Node vs Python: como rodar suites mistas no `TestRunner`?

---

## 5. RECUPERAÇÃO (CENÁRIOS E GARANTIAS REALISTAS)

### 5.1 Matriz de cenários

| Cenário | Detecção | Ação automática | Garantia | Limitação (não prometido) |
|---------|----------|-----------------|----------|---------------------------|
| **(a) Nova versão não inicia** | Health-check `startup` falha / timeout | Rollback código + restart serviço anterior | Código revertido | Não recupera migração de banco já aplicada |
| **(b) Inicia mas falha teste funcional** | `Verificacao.saudavel=false` | Rollback código + (se houver) rollback banco via snapshot | Versão anterior restaurada | Dados gravados pela versão nova **não** são apagados automaticamente |
| **(c) Interrompido durante atualização** | DeployManager detecta sinal no meio | Se atômico: nada. Se não: recovery agent detecta inconsistência → rollback completo | Depende de atomicidade do deploy | Deploy não atômico → janela de inconsistência |
| **(d) Banco/arquivos mutaram** | Migração rodou, ou escrita direta | Rollback código + **restore de snapshot/backup ponto-no-tempo** (se existe) | Dados consistentes com versão anterior | **Sem snapshot → irreversível**. Log de operações para auditoria manual. **Restaurar banco pode perder dados posteriores.** |
| **(e) Efeito externo irreversível** | Email enviado, payment processado, webhook chamado, hardware acionado | **Não tenta desfazer**. Registra, notifica humano, compensa se possível | Honestidade: não promete o impossível | Requer processo humano de compensação |
| **(f) Versão anterior também falha** | Rollback feito, mas health-check falha na versão anterior | **Para automaticamente**. Escalação humana imediata. Não tenta rollback de rollback. | Evita loop infinito | Requer intervenção manual para diagnosticar causa raiz comum. **Serviço recuperado não significa incidente resolvido.** |

### 5.2 `RecoveryAgent` — mecanismo mínimo independente
- Binary/script standalone (linguagem a definir — **validar em casa**)
- **Não importa módulos do Charles**. Só lê: `state/recovery/<incidenteId>.json` + config mínima
- Capacidades: `rollback_code`, `rollback_db`, `restart_service`, `notify_human`, `halt`
- Executado por systemd/cron/process supervisor **fora** do processo principal do Charles
- Contador de tentativas de recovery por incidente persistido; se `>= MAX_RECOVERY_ATTEMPTS` (3 — **proposta**) → **PARADA DEFINITIVA + ESCALAÇÃO HUMANA**

### 5.3 Requisito de validação prévia
- **Recuperação deve ser testada antes de habilitar implantação em produção.**
- Cenários a–f exercidos em ambiente de teste/staging com falhas injetadas.
- Evidência de teste de recuperação registrada em auditoria.

---

## 6. CONTRATOS CONCEITUAIS (DADOS — PROPOSTAS)

> Nomes são **propostas**. Não são classes comprovadamente existentes. **Alinhar com schemas existentes no repositório.**

### 6.1 Incidente
```json
{
  "incidenteId": "uuid",
  "timestamp": "ISO8601",
  "fonte": "auditoria|metrica|ferramenta|teste|usuario",
  "sintomas": ["string"],
  "severidade": "baixa|media|alta|critica",
  "contextoSanitizado": { "chave": "valor" },
  "status": "novo|classificado|reproduzindo|corrigindo|testando|revisando|aprovando|aplicando|verificando|recuperando|concluido|arquivado|escalado|cancelado_usuario",
  "contadores": { "reproducao": 0, "correcao": 0, "revisao": 0, "deploy": 0, "recovery": 0 }
}
```

### 6.2 Diagnóstico (Classificação)
```json
{
  "incidenteId": "uuid",
  "tipo": "bug|config|indisponibilidade",
  "componenteAfetado": "string",
  "hipoteseRaiz": "string",
  "reproduzivel": true,
  "prioridade": "P1|P2|P3",
  "tags": ["string"],
  "classificadorId": "agente|humano",
  "confianca": 0.87,
  "alternativasConsideradas": ["..."]
}
```

### 6.3 Reprodução
```json
{
  "incidenteId": "uuid",
  "sucesso": true,
  "passos": ["passo 1", "passo 2"],
  "ambienteIsoladoId": "container-uuid",
  "logs": ["linha 1", "linha 2"],
  "artefatos": { "arquivo": "hash" },
  "erro": null,
  "tentativa": 1
}
```

### 6.4 Correção Candidata
```json
{
  "incidenteId": "uuid",
  "diff": "unified diff string",
  "arquivosAfetados": ["domain/nemotron.py", "tests/test_nemotron.py"],
  "testesRegressao": ["TestNemotronStreaming::test_event_loop_closed"],
  "hipoteseCorrecao": "Fechar client assíncrono no finally do ciclo de vida",
  "hashVersaoTestada": "sha256:abc123...",
  "autorId": "corretor-agent-uuid",
  "branchManutencao": "regen/incidente-uuid/1"
}
```

### 6.5 Resultado de Testes
```json
{
  "correcaoId": "uuid",
  "passou": true,
  "relatorio": { "unitarios": "passed", "contrato": "passed", "integracao": "passed", "seguranca": "passed", "concorrencia": "passed", "recuperacao": "skipped" },
  "cobertura": { "domain/nemotron.py": 0.92 },
  "metricas": { "latencia_p99_ms": 145, "taxa_erro": 0.001 },
  "hashVersaoTestada": "sha256:abc123...",
  "duracaoSegundos": 420
}
```

### 6.6 Revisão
```json
{
  "correcaoId": "uuid",
  "aprovada": true,
  "revisorId": "revisor-agent-uuid",
  "comentarios": ["Correção mínima, sem efeito colateral aparente"],
  "riscosIdentificados": ["Pequena chance de race condition"],
  "checklist": { "seguranca": true, "contratos": true, "performance": true, "observabilidade": true, "independencia_autor": true },
  "timestamp": "ISO8601"
}
```

### 6.7 Aprovação
```json
{
  "correcaoId": "uuid",
  "hashVersaoAprovada": "sha256:abc123...",
  "aprovadorId": "usuario-uuid",
  "timestamp": "ISO8601",
  "escopoAprovado": ["domain/nemotron.py", "tests/test_nemotron.py"],
  "expiracao": "ISO8601",
  "assinatura": "ed25519:...",
  "sessaoId": "sessao-uuid"
}
```

### 6.8 Atualização (Deploy)
```json
{
  "correcaoId": "uuid",
  "sucesso": true,
  "versaoAnteriorHash": "sha256:def456...",
  "versaoNovaHash": "sha256:abc123...",
  "tempoDeploySegundos": 12,
  "rollbackAutomatico": false,
  "saudePosDeploy": { "latencia_p99_ms": 140, "taxa_erro": 0.0005, "iniciou_ok": true },
  "steps": ["backup", "apply", "migrate", "verify", "commit"]
}
```

### 6.9 Recuperação
```json
{
  "cenario": "b",
  "acao": "RollbackCodigo",
  "sucesso": true,
  "evidencias": ["symlink reverted", "service restarted", "health-check passed"],
  "tempoDecorridoSegundos": 8,
  "versaoRestauradaHash": "sha256:def456..."
}
```

### 6.10 Registro de Auditoria (sanitizado, assinado)
```json
{
  "eventoId": "uuid",
  "timestamp": "ISO8601",
  "tipo": "incidente_detectado|classificado|reproduzido|corrigido|testado|revisado|aprovado|aplicado|verificado|recuperado|cancelado",
  "incidenteId": "uuid",
  "ator": "detector|classificador|reprodutor|corretor|testrunner|revisor|usuario|deploymanager|healthmonitor|recoveryagent",
  "detalhesSanitizados": { "chave": "valor" },
  "hashVersaoEnvolvida": "sha256:...",
  "assinatura": "ed25519:..."
}
```

---

## 7. MATRIZ GERAL DE DESENVOLVIMENTO (Coordenação de Projetos/Missões/Tarefas)

> Esta matriz coordena **todo o Charles**, não só autorregeneração. A autorregeneração é uma missão especializada dentro desta estrutura.

| Dimensão | Descrição | Aplicação à Autorregeneração |
|----------|-----------|------------------------------|
| **Projetos** | Repositórios autorizados (Charles core, plugins, projetos do usuário) | Charles core (auto-evolução) + projetos do usuário (regeneração solicitada) |
| **Missões** | Objetivo com plano, tarefas, dependências, responsáveis, critérios de aceite, aprovação, execução, revisão, resultado | Missão "Autorregeneração: incidente #uuid" — tarefas = etapas do fluxo |
| **Tarefas** | Unidade de trabalho delegável a agente; identidade, contexto, escopo, ferramentas, limites, estado, resultado, erro, relação com missão, registro de aprovações | Cada etapa (detecção, classificação, ...) = tarefa; dependências sequenciais |
| **Agentes** | Planejador, Executor, Revisor, Testador (papéis, não processos permanentes) | `Detector`, `Classificador`, `Reprodutor`, `Corretor`, `TestRunner`, `Revisor`, `DeployManager`, `HealthMonitor`, `RecoveryAgent` |
| **Dependências** | Grafo acíclico entre tarefas; blocantes, paralelas, opcionais | Fluxo linear com ramificações em falha; paralelismo em TestRunner (suites) |
| **Ambientes** | Dev (branch), Teste (container efêmero), Produção (deploy atômico) | Três ambientes obrigatórios; promoção só via aprovação hash-exato |
| **Testes** | Unidade, contrato, integração, segurança, concorrência, recuperação, API real, navegador, hardware | Por fase: fase 0–3 = unit/contrato; fase 4 = integração+recuperação; fase 8 = E2E+caos |
| **Entregas** | Artefato versionado + evidências + documentação + matriz de requisitos | Cada fase entrega: schemas, serviço, agente, interface, testes, docs atualizados |

### 7.1 Papéis dos agentes na autorregeneração (resumo)

| Agente | Papel principal | Ferramentas permitidas | Limites |
|--------|----------------|------------------------|---------|
| `DetectorIncidentes` | Planejador (passivo) | Ler auditoria, métricas | Sem escrita, sem rede |
| `Classificador` | Executor (LLM) | Ler incidente, base de conhecimento | Sem produção, timeout 60s |
| `Reprodutor` | Executor | Orquestrar container, executar passos | Container efêmero, rede mockada |
| `Corretor` | Executor (LLM + tools) | Ler código, editar (allowlist), criar testes | Branch isolado, sem rede, sem segredos |
| `TestRunner` | Testador | Rodar suites, coletar relatórios | Container teste, paralelismo controlado |
| `Revisor` | Revisor (LLM + validadores) | Ler diff, testes, contratos | Sem escrita, sem rede, independência verificada |
| `Aprovacao` | Controle (server-side) | Validar hash, PIN, sessão, escopo | Stateless, assina log |
| `DeployManager` | Executor (crítico) | Backup, apply, migrate, verify, rollback | Lock componente, transação, health-check |
| `HealthMonitor` | Planejador (passivo) | Ler métricas, comparar baseline | Sem escrita |
| `RecoveryAgent` | Executor (standalone) | Rollback_code, rollback_db, restart, notify | Fora do processo principal, contador persistido |

---

## 8. MATRIZ GERAL DE PROCESSAMENTO (Runtime — Todo Charles)

| Componente | Fila(s) | Prioridade | CPU/Memória (proposta) | Limites NVIDIA | Concorrência | Reserva Produção | Prevenção Duplicação | Métricas Eficiência |
|------------|---------|------------|------------------------|----------------|--------------|------------------|----------------------|---------------------|
| `DetectorIncidentes` | `audit.events` (stream) | Baixa (background) | 0.1 core / 64MB | 0 | 1 instância | Não | Offset checkpoint + dedup por hash sintomas | Latência detecção, taxa falsos positivos/negativos |
| `Classificador` | `incidents.classify` | Média | 0.5 core / 256MB | 1 chamada NIM/classificação | 1 por incidente | Não | `incidenteId` lock | Tempo classificação, concordância humano |
| `Reprodutor` | `incidents.reproduce` | Alta | 1 core / 1GB + container | 0 | 1 por incidente | Não | `incidenteId` lock + ambiente isolado | Taxa reprodução, tempo médio, flakiness |
| `Corretor` | `incidents.correct` | Alta | 1 core / 512MB | N chamadas NIM (config) | 1 por incidente | Não | Branch lock por incidente | Tamanho diff, testes gerados, tempo |
| `TestRunner` | `tests.run` | Alta | 2 cores / 2GB + containers | 0 | Paralelo por suite (max 4) | Não | Suite lock + hash versão | Cobertura, tempo total, taxa passagem |
| `Revisor` | `incidents.review` | Média | 0.5 core / 256MB | 1 chamada NIM/revisão | 1 por correção | Não | `correcaoId` lock | Tempo revisão, riscos detectados, veto rate |
| `Aprovacao` | `approvals.request` (síncrono) | Crítica | 0.1 core / 32MB | 0 | 1 por solicitação | Sim (sempre disponível) | Hash + sessão + expiração | Latência aprovação, taxa expiração |
| `DeployManager` | `deploy.execute` | Crítica | 1 core / 512MB | 0 | 1 por componente (lock) | Sim (janela de manutenção) | Lock componente + hash versão | Tempo deploy, taxa rollback, downtime |
| `HealthMonitor` | `metrics.health` (stream) | Baixa | 0.1 core / 64MB | 0 | 1 instância | Sim (sempre ativo) | Janela deslizante | Latência alerta, precisão health-check |
| `RecoveryAgent` | `recovery.trigger` (evento) | Crítica | 0.5 core / 128MB | 0 | 1 por incidente | Sim (standalone) | Contador persistido + idempotência | Tempo recovery, taxa sucesso, escalações |
| **Gerente Missões** | `missions.schedule` | Média | 0.5 core / 256MB | N chamadas NIM/planejamento | 1 instância | Sim | Estado missão persistido | Throughput missões, tempo médio, taxa falha |
| **Oficina (Git/Exec)** | `workshop.tasks` | Variável | Configurável | 0 | Limitado por pool | Não | Worktree lock | Tempo execução, taxa conflito |
| **Cabine (UI/API)** | `api.requests`, `ws.updates` | Variável | 1 core / 512MB | 0 | Horizontal (stateless) | Sim | Sessão + request ID | Latência P99, throughput, erro rate |

> **Notas:**
> - **Limites NVIDIA**: chamadas ao modelo Nemotron via NIM; configuráveis por agente/fase; circuit breaker em 429/5xx.
> - **Reserva Produção**: componentes marcados "Sim" têm capacidade garantida (não preemptados por tarefas de dev/teste).
> - **Prevenção Duplicação**: locks por `incidenteId`/`correcaoId`/`componente` + idempotência por hash.
> - **Métricas Eficiência** coletadas automaticamente; base para decisões de escala e tuning.

---

## 9. AMBIENTE ISOLADO PARA EVOLUIR O PRÓPRIO CHARLES (Auto-evolução)

### 9.1 Princípio
O Charles pode evoluir a si mesmo (auto-regeneração) **usando o mesmo fluxo** que usa para projetos do usuário, mas com **guarda-rede adicionais**.

### 9.2 Configuração dedicada (`config.auto_regeneration.self_evolution` — **proposta a validar**)
```yaml
self_evolution:
  enabled: false  # default false, só true após aprovação de escopo explícita (missão dedicada)
  allowed_components: []  # lista explícita; vazia = nada permitido
  forbidden_components:
    - auth/**
    - approval/**
    - security/**
    - deploy/**
    - config/auto_regeneration.yaml
    - bootstrap.py
  additional_gates:
    - require_human_review: true  # revisor humano obrigatório além do LLM
    - require_double_approval: true  # **proposta**: dois usuários aprovam
    - extended_verification_window: 3600  # **proposta**: 1h observação
    - mandatory_canary: true  # **proposta**: deploy canário 1% → 10% → 100%
```

### 9.3 Processo de auto-evolução (adicional ao fluxo padrão)
1. **Detector** identifica incidente em componente permitido
2. **Classificador** marca `self_evolution: true`
3. **Corretor** roda com allowlist restrita + forbidden list bloqueada no DeployManager
4. **Revisor LLM** + **Revisor Humano** (obrigatório) → ambos devem aprovar
5. **Aprovação Dupla** (**proposta**): dois usuários autenticados aprovam o **mesmo hash**
6. **Deploy Canário** (**proposta**): `DeployManager` executa canário com métricas comparativas
7. **Verificação Estendida** (**proposta**): 1h janela + métricas de negócio
8. **Rollback Automático** em qualquer anomalia (limiar mais sensível)
9. **Auditoria Reforçada**: log assinado + diff + aprovações + métricas canário

> **Regra:** Auto-evolução **nunca** roda em produção sem `self_evolution.enabled=true` + aprovação de escopo prévia (missão dedicada registrada em auditoria).

---

## 10. ATUALIZAÇÃO DE PRODUÇÃO SOMENTE APÓS AUTORIZAÇÃO

### 10.1 Fluxo de gate de produção
```
Correção testada + Revisão aprovada
         ↓
Apresentação ao usuário: diff, hash, riscos, testes, métricas baseline
         ↓
Usuário digita PIN → Confirma "Aprovar esta versão exata (hash: abc123...)"
         ↓
Serviço Aprovação valida: hash, expiração, escopo, sessão, assinatura
         ↓
Se válido → DeployManager inicia (lock componente, pausa missões novas)
         ↓
Deploy atômico → Health-check → Verificação janela
         ↓
Sucesso → CONCLUÍDO | Falha → ROLLBACK AUTOMÁTICO → RECUPERAÇÃO
```

### 10.2 Requisito confirmado
- **Sua autorização é necessária para implantar a versão testada em produção.**
- Nenhum deploy sem aprovação humana válida e vigente.
- Hash na aprovação = hash no deploy = hash testado. Qualquer divergência → abort.
- Feature flag `auto_regeneration.enabled` controla se o ciclo roda automaticamente. Se `false`: detector ainda cria incidentes, mas para em `classificado` aguardando trigger manual.
- Kill switch global: `auto_regeneration.kill_switch = true` para parar tudo imediatamente (interface + API).
- Rollback manual sempre disponível na interface durante verificação (botão "Rollback Agora" com PIN).

---

## 11. ROTEIRO DE CHEGADA EM CASA (Substitui seção de implementação)

> Execute estes passos **na máquina de casa**, antes de qualquer alteração no código.

### 11.1 Preservar trabalho local
- [ ] `git status` → confirme branch, commits locais, alterações não commitadas
- [ ] Anote: branch atual, commit HEAD, stash existentes, processos rodando
- [ ] **Não faça stash, não troque branch, não commit, não rode testes, não instale nada.**

### 11.2 Conferir estado do repositório (somente leitura)
- [ ] `git log --oneline -10` → histórico recente
- [ ] `git branch -a` → branches locais/remotos
- [ ] Verifique arquivos-chave existem: `config.py`, `bootstrap.py`, `application/nemotron_manager.py`, `auditoria/`, `approval/`, `auth/`, `deploy/`, `health/`, `persistence/`, `state/`, interface (Cabine, Missão, Oficina)

### 11.3 Comparar esta preparação com o código real
- [ ] Para cada item em **Dependências de estabilização (1.3)**: confirme se existe, como funciona, gaps
- [ ] Para cada **Decisão técnica a validar (4.2, 9.2, 10.2)**: documente o estado atual no repositório
- [ ] Mapeie **Contratos Conceituais (6)** para schemas/classes existentes
- [ ] Identifique onde a **Matriz de Desenvolvimento (7)** e **Matriz de Processamento (8)** divergem da arquitetura real
- [ ] Liste componentes de interface existentes (Missão, Cabine, Oficina) e como estender

### 11.4 Apresentar diferenças e obter autorização
- [ ] Produza relatório curto: `PREPARACAO-vs-REPOSITORIO.md` com:
  - Itens já implementados (aproveitar)
  - Itens divergentes (adaptar especificação)
  - Itens faltantes (implementar)
  - Riscos/dependências descobertos
- [ ] **Não faça commits, não troque branch, não implante.**
- [ ] Aguarde sua autorização explícita para iniciar implementação (fase a fase, com testes)

### 11.5 Autorização para prosseguir
- Só após sua confirmação: crie branch `feature/auto-regeneration-v3` (ou nome acordado)
- Implemente fase a fase conforme Matriz de Desenvolvimento (7.1)
- Cada fase: testes primeiro → código → testes passam → regressão completa → commit atômico → atualize `docs/V3-PROGRESSO.md`

---

## 12. PONTOS DE DECISÃO FUNCIONAL PENDENTES (para validar em casa)

| Decisão | Proposta | Sua autorização define |
|---------|----------|------------------------|
| Feature flag default produção | `auto_regeneration.enabled = false` | Sim/Não/Outro valor |
| Auto-evolução do Charles | `self_evolution.enabled = false` inicialmente | Habilitar quando? |
| Aprovação dupla auto-evolução | Dois usuários aprovam mesmo hash | Exigir? |
| Janela verificação padrão | 10 min | Valor final |
| Max tentativas recovery | 3 | Valor final |
| Notificação escalação | Interface toast + log (proposta) | Canal(es) |
| Retenção artefatos | 7 dias / 50 incidentes (proposta) | Política final |
| Métricas saúde obrigatórias | Latência P99, taxa erro, throughput, filas, uptime (proposta) | Lista final |

> **Todas as decisões técnicas (isolamento, hash, deploy, RecoveryAgent linguagem, etc.) ficam para validação no repositório em casa.**

---

**Fim do Documento 1.**