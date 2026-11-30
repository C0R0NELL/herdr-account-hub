# TDD — Auto change account

Data: 2026-11-28. Status: implementação local Codex validada com dados fictícios.
Base de implementação: versão publicada 0.5.3 e código local. Este documento reúne o desenho
técnico, os cenários de desenvolvimento orientado por testes e os critérios de
revisão. As pendências estão identificadas; não devem virar requisitos presumidos.

## 1. Objetivo e escopo

Coordenar as contas cadastradas como um conjunto de alternativas de uso: quando
a conta atual chegar ao percentual restante configurado, escolher outra conta
do mesmo provedor, disponível e com o reset de janela mais próximo.

A troca continua tendo o alcance da instalação local do agente: usuário e
diretórios de credenciais configurados. Não é uma troca por conversa. Cada monitor
atua na máquina onde executa; mudar o foco visual para uma machine do Herdr não
deve redirecionar um monitor local nem misturar armazenamentos de duas máquinas.

Codex e Claude permanecem separados. O comportamento pretendido contempla ambos;
a aplicação e recarga do Claude ainda precisam de validação própria. Não declarar
equivalência com o Codex enquanto isso não estiver demonstrado.

**Escopo confirmado depois do planejamento:** o usuário escolheu entregar Codex
primeiro e deixar Claude para depois. O modal informa `Codex only`; a automação
não troca credenciais Claude. Os cenários Claude permanecem para uma entrega futura.

## 2. Decisões acordadas

| ID | Decisão |
| --- | --- |
| D01 | Nunca selecionar uma conta Claude para substituir Codex, nem o inverso. |
| D02 | O percentual representa **saldo restante**, não percentual consumido. |
| D03 | Um único limiar, entre 3 e 95, governa tanto a saída da conta atual quanto a elegibilidade das alternativas. Não existe um segundo filtro fixo de 3%. |
| D04 | Trocar quando alguma janela aplicável da conta atual tiver saldo restante menor ou igual ao limiar. A candidata precisa estar estritamente acima dele em todas as suas janelas aplicáveis. |
| D05 | Entre as candidatas elegíveis, priorizar o próximo reset de janela mais próximo, considerando data e hora. Considerar as janelas retornadas, incluindo 5 horas e semanal quando presentes. |
| D06 | Aplicar a conta pelo mecanismo de troca que o plugin já utiliza. Preservar as verificações, a identidade UUID, o histórico e a recuperação de falhas. |
| D07 | A tecla `p` abre um modal com exatamente os três controles descritos abaixo. A interface do plugin continua em inglês. |
| D08 | A configuração fica salva. A verificação continua em segundo plano quando o picker é fechado com Esc. A automação começa desativada. |
| D09 | `Ignore temp chats: yes` autoriza Force automático nas trocas automáticas. `no` exige Force manual. O padrão conservador apresentado é `no`. |
| D10 | Sem alternativa elegível, manter a conta atual, avisar e continuar verificando. Não encerrar os chats por falta de alternativa. |
| D11 | Se a conta atual esgotar, o próprio agente poderá apresentar falta de limite. Uma troca posterior não promete retomar uma tarefa que já foi interrompida. |
| D12 | Reutilizar a rotina de leitura e o cache existentes. Reservas mantêm o TTL padrão de 120 segundos; após o relato de atraso, a conta ativa usa 15 segundos ou o TTL configurado se menor. Respeitar configuração, falhas, cooldown e `Retry-After`. |
| D13 | Não condicionar a verificação ao fim de um turno nem adicionar uma consulta por requisição do agente. A automação decide a partir das atualizações de uso disponíveis. |
| D14 | Verificações são silenciosas. Avisar sobre ativação, trocas e situações que exigem atenção; não repetir o mesmo aviso a cada ciclo. |
| D15 | Mostrar no picker se a automação está ativa e o limiar configurado. A tecla `p` também permite consultar e desligar. |

### Modal de configuração

| Controle visível | Valores | Significado |
| --- | --- | --- |
| `Auto change on` | `yes / no` | Habilitar ou desabilitar a automação. |
| `When remaining` | Número de 3 a 95 | Percentual restante usado na saída e na escolha da próxima conta. |
| `Ignore temp chats` | `yes / no` | Autorizar ou exigir confirmação manual para descartar chats temporários durante uma troca automática. |

O usuário sugeriu inicialmente uma terceira configuração sem descrevê-la. Ela
foi definida depois como `Ignore temp chats`. **Intervalo de verificação não é
um quarto controle deste modal.**

Ao habilitar a automação, informar que continuará trabalhando com o picker
fechado. Ao habilitar Force automático, avisar que os chats temporários serão
fechados e que o conteúdo não salvo será perdido. A autorização deve persistir
como configuração explícita, não ser deduzida de uma troca manual anterior.

Exemplo de status: `Auto change: ON | 10% remaining`. A apresentação final deve
seguir o estilo do picker. A automação aguardando uma condição deve aparecer
como tal; não afirmar que uma conta foi aplicada antes da confirmação real.

## 3. Regra de decisão

### Disponibilidade

Usar os percentuais originais das janelas, não o texto arredondado exibido no
picker nem somente a janela escolhida para a coluna compacta.

Para uma janela com consumo válido:

```text
restante_da_janela = 100 - percentual_consumido
restante_da_conta = menor restante entre as janelas aplicáveis

gatilho: restante_da_conta_atual <= limiar
candidata: mesmo provedor, outra UUID e restante_da_conta > limiar
```

Uma janela aplicável bloqueada pelo provedor impede tratar a conta como
disponível. A normalização desses sinais deve ser validada contra a resposta
real do provedor; não deduzir disponibilidade apenas de um plano ou rótulo.

Exemplo com limiar de 10%:

| Conta fictícia | Restante 5h | Restante semanal | Próximo reset | Resultado |
| --- | --- | --- | --- | --- |
| Atual | 10% | 80% | 40 minutos | Dispara a busca. |
| A | 50% | 9% | 5 minutos | Inelegível: semanal abaixo do limiar. |
| B | 11% | 70% | 20 minutos | Elegível. |
| C | 40% | 60% | 8 minutos | Escolhida antes de B. |
| D | 10% | 90% | 2 minutos | Inelegível: igualdade não basta para entrar. |

Uma conta que reporte apenas uma janela é avaliada por essa janela. Não inventar
uma janela semanal ou de 5 horas ausente. A seleção das janelas aplicáveis deve
respeitar o provedor e, quando existir, o escopo/modelo do limite.

### Ordenação e aplicação

1. Identificar com segurança o provedor e o login atual daquele armazenamento.
2. Confirmar leitura válida da conta atual e ocorrência do gatilho.
3. Filtrar outras contas cadastradas do mesmo provedor com leitura válida e
   disponibilidade acima do mesmo limiar em todas as janelas aplicáveis.
4. Ordenar pelo menor instante futuro de reset informado entre as janelas
   aplicáveis de cada candidata. Comparar timestamps, não datas formatadas.
5. Revalidar a seleção e a autorização imediatamente antes da troca.
6. Usar a transação de troca existente. Notificar sucesso somente depois da
   confirmação do backend e da recarga, quando suportada.

As datas consideradas são os resets automáticos das janelas. Não confundir com
o vencimento dos créditos de reset da coluna do picker. Esta funcionalidade não
autoriza consumir esses créditos automaticamente.

Se a conta atual continuar acima do limiar, não trocar apenas porque outra
conta tem um reset próximo. Não selecionar novamente a UUID atual.

Critérios para empate, ausência de datas ou falha de uma candidata estão nas
pendências. Não inventar esses critérios durante a implementação.

## 4. Cache, execução e consistência

### Uma fonte de dados

Reutilizar `usage_rows()` e o armazenamento atual de uso, que já são protegidos
pelo lock do plugin. O monitor e o picker devem compartilhar os resultados:
abrir dois pickers não pode criar duas automações ou duas séries de consultas.

`cached` por si só não significa inválido: uma leitura armazenada, recente e sem
erro pode servir à decisão. Uma leitura vencida, com erro, sem percentuais
suficientes ou com autenticação recusada não pode autorizar uma troca. Não
transformar erro de leitura em saldo zero ou saldo disponível.

Reaproveitar o TTL configurado, cujo padrão atual é 120 segundos, para as reservas.
A conta ativa usa 15 segundos, ou o TTL configurado se menor, pela mesma rotina
e cache. Consultar a ativa primeiro e só atualizar reservas quando faltarem
candidatas válidas em cache para uma troca necessária. Não usar
refresh forçado em todo ciclo para contornar cache, cooldown ou `Retry-After`.
O tempo de rede e os recuos da API podem aumentar a demora. Um timestamp de
reset já passado exige atualizar a informação; não significa saldo restaurado
sem confirmação do provedor.

O monitor usa a mesma rotina quando o picker estiver fechado. A implementação
estende o ciclo de vida da leitura anterior, que dependia de um comando ou
picker aberto; não introduz outra fonte de dados de uso.

Na implementação, falhas permanentes de leitura também registram o instante da
tentativa e o hash do payload no cache compartilhado. Isso evita repetir a chamada
em cada ciclo do monitor; respeita retries já agendados, refresh manual e um login
novo, sem marcar a leitura antiga como atualizada.

### Ciclo de vida e concorrência

- Executar no máximo um monitor por escopo local de configuração/credenciais.
- Resolver HOME, XDG, `CODEX_HOME` e configurações do plugin de forma portátil.
  Nenhum caminho deve ficar preso a um usuário, VPS ou WSL específicos.
- Salvar configuração e estado fora dos checkouts, sob a identidade oficial
  estável. Atualizar o plugin não pode perder contas nem a configuração.
- Serializar decisões e trocas usando os mecanismos existentes. Revalidar a
  conta atual para não aplicar uma decisão antiga após uma troca manual,
  re-login ou alteração externa de credenciais.
- Ler alterações de configuração durante a execução. `_load_settings()` hoje é
  chamado na importação; isso, sozinho, não faz um monitor notar `p` alterado.
- Manter o picker utilizável enquanto o monitor consulta uso ou espera recarga.
  Não deixar processos órfãos, locks indefinidos ou credenciais em logs.

A forma de iniciar, supervisionar e parar esse processo ainda requer validação
do ciclo de vida oficial dos plugins Herdr. Continuar com o picker fechado está
acordado; executar com Herdr encerrado ou instalar um serviço permanente do
sistema não foi acordado.

## 5. Chats temporários e execução em andamento

Com `Ignore temp chats: no`, o monitor deve aguardar confirmação manual e
notificar uma vez. Se o picker estiver fechado, não existe autorização para
descarte: o usuário precisa conseguir abrir o picker e concluir ou cancelar o
Force pelo fluxo existente.

Com `yes`, usar o mesmo mecanismo de Force existente, passando as UUIDs exatas
dos temporários identificados e preservando as revalidações. Não chamar
`thread/delete`, fechar painéis Herdr ou matar processos de agentes por fora
do mecanismo atual de recarga. Revalidar a opção antes do descarte; desligá-la
não pode ser ignorado por uma decisão antiga ainda pendente.

O consentimento automático não torna o conteúdo temporário recuperável. Se
houver falha depois do descarte, preservar o aviso existente de possível perda,
mesmo que as credenciais anteriores sejam restauradas.

A detecção do limiar não exige que o turno termine. A aplicação continua sujeita
à espera por trabalho ativo, aos prazos e ao rollback do mecanismo de troca
existente. Não prometer interrupção nula, cota suficiente até a recarga ou retomada
automática de uma tarefa que já terminou com erro de limite.

## 6. Visibilidade e avisos

Usar mensagens em inglês e o canal de notificação já utilizado pelo plugin.
Não acrescentar um badge separado como requisito: essa funcionalidade foi
removida anteriormente a pedido do usuário.

| Situação | Comportamento esperado |
| --- | --- |
| Automação ativada | Informar que continua em segundo plano. |
| Leitura normal ou percentual alterado | Atualizar internamente, sem notificação. |
| Troca confirmada | Informar provedor, conta escolhida e motivo. |
| Force automático executado | Informar também que chats temporários foram fechados. |
| Nenhuma candidata | Mostrar `No eligible accounts available`; manter a atual e continuar verificando. |
| Force manual necessário | Mostrar que aguarda confirmação e como abrir o picker. |
| Leitura inválida ou falha relevante | Mostrar o impedimento, sem fingir sucesso. |

Deduplicar avisos pela mudança de estado/ocorrência. A mesma falta de alternativa
ou confirmação pendente não gera um aviso em cada ciclo ou ao reabrir o picker.
Se a condição for resolvida e ocorrer novamente, ela pode voltar a ser avisada.
O status visível deve refletir a situação atual, não uma mensagem antiga.

## 7. Plano de testes primeiro

Todos os testes usam contas fictícias, relógio controlado e backends simulados.
Nenhum teste deve consumir limite real, renovar um login real ou reiniciar um
daemon real de trabalho. O teste opcional com o binário Codex continua isolado;
os testes de terminal ncurses permanecem no gate normal do repositório.

Para cada entrega: escrever um teste comportamental, vê-lo falhar pela razão
correta, implementar a menor alteração, vê-lo passar e só então refatorar.
Testar seleção e aplicação por suas interfaces, não repetir o algoritmo no teste.

### Matriz de aceitação

| Teste | Cenário e resultado esperado |
| --- | --- |
| T01 | Automação desativada: nenhuma troca ou worker adicional ao abrir o picker. |
| T02 | Limiares 3 e 95 aceitos; valores fora da faixa, ausentes ou não numéricos tratados explicitamente. |
| T03 | Atual com 10% e limiar 10 dispara; candidata com exatamente 10% não entra; acima de 10% entra. |
| T04 | Conta com 80% em 5h e 0% semanal é excluída. Janela semanal abaixo do limiar também dispara a saída da atual. |
| T05 | Conta com apenas uma janela válida é avaliada sem inventar a segunda. Dados insuficientes não autorizam troca. |
| T06 | Outra conta do mesmo provedor é escolhida; outro provedor e a UUID atual nunca são candidatas. |
| T07 | Dentre candidatas válidas, vence o reset mais próximo, incluindo quando ele é semanal. Comparação considera horas, minutos e segundos. |
| T08 | Atual acima do limiar permanece selecionada, mesmo que outra conta tenha reset mais próximo. |
| T09 | Sem candidatas, manter a atual; avisar uma vez e continuar verificando. |
| T10 | Uma candidata torna-se elegível depois: trocar, inclusive se a atual já estiver esgotada, sem inventar um prompt para retomar tarefa. |
| T11 | Cache recente e sem erro é reutilizado; cache vencido, erro, recusa de login ou sinal de bloqueio não autoriza uma candidata. |
| T12 | Relógio avança além do TTL: a rotina compartilhada atualiza quando permitido. Picker e monitor não duplicam a consulta. |
| T13 | Resposta 429 ou `Retry-After`: respeitar recuo, manter informação verdadeira e evitar avisos repetidos. |
| T14 | Fechar o picker com Esc mantém o monitor; reabrir mostra configuração e estado atuais. |
| T15 | Dois pickers/inícios concorrentes mantêm um único monitor; nenhuma troca duplicada acontece. |
| T16 | Uma data de reset passada não vira saldo restaurado sem nova leitura válida. |
| T17 | `Ignore temp chats: no`: nenhum descarte; aguardar Force manual, inclusive com picker fechado. |
| T18 | `Ignore temp chats: yes`: usar Force existente, revalidar IDs e confirmar conta aplicada; notificar descarte. |
| T19 | Desligar auto ou Force antes da aplicação impede executar uma decisão ainda pendente com consentimento antigo. |
| T20 | Troca manual, re-login ou mudança externa entre leitura e aplicação invalida/reavalia o plano antigo. |
| T21 | Falha ao aplicar/recuperar mantém diagnóstico verdadeiro; nunca marcar sucesso só porque a gravação de credenciais ocorreu. |
| T22 | Registros UUID, IDs e títulos dos chats salvos, diretórios e histórico permanecem preservados. |
| T23 | Modal `p` mostra três controles, valida valores, salva ao confirmar e cancela sem mudança. Segue teclado/mouse e telas pequenas existentes. |
| T24 | Configuração persiste fora do checkout; instalação/upgrade não cria credenciais novas nem autentica em provedores. |
| T25 | Cenários equivalentes de seleção para Claude; recarga só aprovada depois de teste específico da integração, sem presumir comportamento Codex. |
| T26 | Homes e estados fictícios distintos representam duas máquinas/usuários: não há leitura nem alteração cruzada. |

### Entregas pequenas

1. **Seleção testável:** regras D01–D05 sobre snapshots de uso, sem processos ou
   APIs reais. Resolver empates e datas ausentes antes de fechar esses testes.
2. **Configuração e modal:** controles, persistência, leitura de alterações,
   validação, confirmação e aviso de descarte. Reutilizar o estilo existente.
3. **Monitor compartilhado:** cache, TTL, singleton, ciclo de vida e estado
   consultável com picker fechado. Testar encerramento e atualização do plugin.
4. **Aplicação Codex:** transação existente, conta atual revalidada, Force manual
   ou automático, deduplicação de avisos e recuperação de falhas.
5. **Validação Claude:** demonstrar aplicação às execuções em andamento antes de
   habilitar promessa equivalente; manter beta e limitação explícita enquanto pendente.

Arquivos prováveis: `switcher.py`, testes em `tests/` e documentação existente.
Um possível arquivo para as novas regressões é `tests/test_auto_change.py`.
Só alterar o manifesto se o ciclo de vida escolhido realmente exigir isso.

Comandos previstos **após existirem os testes novos**:

```sh
python3 -B -m unittest tests.test_auto_change
python3 -B -m unittest tests.test_usage_picker tests.test_picker_terminal tests.test_codex_machine
python3 -B tests/check_switcher.py
```

Se instalação, configuração ou persistência forem alteradas, executar também
`python3 -B tests/check_managed_upgrade.py` no ambiente isolado com Herdr instalado.
Não criar testes que acessem contas reais para demonstrar sucesso.

## 8. Decisões técnicas da primeira implementação

As escolhas abaixo foram registradas durante a implementação. Complementam os
requisitos, sem criar controles adicionais no modal.

| Assunto | Decisão e validação |
| --- | --- |
| Alcance dos controles | Uma configuração do plugin; nesta entrega aplica-se exclusivamente ao Codex. |
| Limiar inicial | 10%, aceitando casas decimais na faixa de 3 a 95. Sem ativação automática na instalação. |
| Empate de resets | Maior saldo restante; persistindo o empate, UUID estável. |
| Reset ausente/inválido | Excluir da decisão; não inventar datas ou inferir saldo restaurado. |
| Ciclo de vida Herdr | Hook `auto-start` de curta duração invoca uma ação registrada `auto-monitor`, com contexto vazio. Não há daemon destacado nem serviço do sistema. O monitor acompanha o servidor pai, socket e registro do plugin; termina em disable, saída do servidor ou configuração off e é substituído quando o checkout/escopo muda. |
| Provedor ativo | Acompanhar o login cadastrado no armazenamento Codex configurado, independentemente do foco de painel; não depender de qual linha o picker selecionou. |
| Escopo de armazenamento | Capturar o mesmo `CODEX_HOME`, override de SQLite e executável usados na configuração. Aplicar esse ambiente somente no processo do monitor. Não criar um home por conta. |
| Falha de candidata | Conservar rollback, registrar erro e aguardar o TTL antes de tentar novamente; evitar uma cascata de reinícios. Limitar a três inspeções na mesma tentativa quando os temporários mudam continuamente. |
| Escolha manual | Revalidar login, UUID, revisão da configuração e disponibilidade antes de gravar credenciais; nunca aplicar um plano calculado para outra conta. Uma nova conta atual também limpa o recuo da anterior. |
| Ação manual `next` | Preservar o ciclo manual existente. A nova ordenação é usada pela automação. |
| Confirmação pendente | Gravar o alvo no estado privado; ao abrir o picker, selecionar essa conta para o usuário confirmar Enter e Force pelo fluxo existente. |
| Persistência | Configuração separada `auto-change.json`, schema 1, revisão UUID e gravação atômica. Preservar campos desconhecidos e não sobrescrever `config.toml`. Estado e lock ficam na pasta privada de estado. |
| Avisos | Persistir a última ocorrência notificada separadamente do progresso da tentativa; uma nova tentativa do mesmo erro não gera outro aviso sem resolução/mudança da condição. |
| Claude | Adiado por escolha explícita do usuário. T25 não é critério de conclusão da primeira entrega Codex; continua obrigatório antes de oferecer automação Claude. |

O seletor/configuração são cobertos em `tests/test_auto_change.py`; a aplicação
usa o daemon simulado já existente. `tests/test_auto_change_host.py` usa servidores
Herdr descartáveis e proíbe chamadas aos provedores. Testes do picker e ncurses
validam o modal e a confirmação por mouse.

As definições de ciclo de vida foram conferidas na documentação oficial de
[startup e execução](https://herdr.dev/tui/docs/plugins/#startup-hooks) e no código
de comandos de plugins do Herdr. O manifesto Herdr v0.8.0 já suporta `startup`.
O uso de uma ação registrada mantém o hook inicial curto e o trabalho associado
ao servidor, sem um subprocesso destacado sobrevivendo ao comando proprietário.

## 9. Checklist para revisão da implementação

- [x] D01–D15 estão cobertas por seleção, aplicação, configuração e UI; Claude
      permanece explicitamente fora desta primeira entrega.
- [x] Os ciclos RED/GREEN foram observados para seleção, configuração, aplicação,
      UI, startup, cadência de erros, cancelamento sem daemon e avisos persistentes.
- [x] Nenhum filtro fixo de 3% contradiz o limiar configurado.
- [x] Todas as janelas aplicáveis participam da disponibilidade; nenhuma coluna
      resumida ou estimativa de esgotamento substitui os dados de uso.
- [x] Cache compartilhado, TTL e limites da API são respeitados.
- [x] Há um monitor por escopo e um ciclo de vida demonstrado em Herdr isolado.
- [x] Troca de conta reutiliza a implementação existente, sem um motor paralelo.
- [x] Force automático exige configuração explícita e sua perda é comunicada.
- [x] Nenhum aviso é repetido em toda leitura; status e resultado são verdadeiros.
- [x] Não há promessa de resgatar tarefas já interrompidas por limite.
- [x] Não há credenciais, e-mails reais ou caminhos pessoais em testes/documentação.
- [x] HOME, XDG, UUIDs, títulos e histórico continuam preservados nos testes.
- [x] Pendências relevantes foram resolvidas e registradas; Claude não foi tratado
      como validado só porque os mocks passaram.

## 10. Referências e estado do trabalho

- [Regras do repositório](../../AGENTS.md).
- [Implementação atual](../../switcher.py): `next_profile()`, `resolve_kind()`,
  `usage_rows()`, `switch()`, `_ui_apply_account()` e `_temporary_chats_notice()`.
- [Guia atual](../guide.md), incluindo as limitações de Claude Code beta.
- [Investigação de recarga Codex](../solutions/runtime-errors/codex-machine-account-reload.md).
- [Documentação oficial do app-server](https://learn.chatgpt.com/docs/app-server):
  percentuais e instantes de reset das janelas. Receber eventos novos não foi
  escolhido como uma segunda rotina para esta entrega.
- [Plugins Herdr](https://herdr.dev/docs/plugins/): revalidar antes de escolher
  o mecanismo de execução em segundo plano.

A correção do aviso de chats temporários em painéis pequenos, com testes e
nota de investigação, compõe a versão 0.5.3. Ela não implementa esta automação
e deve ser preservada ao continuar o trabalho.

Este documento não implementa a funcionalidade nem altera contas, manifesto ou
configuração real. Versionamento e publicação continuam sujeitos ao `AGENTS.md`.

## 11. Validação da primeira entrega Codex

- `python3 -B tests/check_switcher.py`: passou, incluindo as novas regressões
  de seleção, cache, configuração, aplicação protegida e ciclo de vida do monitor.
- `python3 -B tests/check_managed_upgrade.py`: passou, preservando os registros
  fictícios e `auto-change.json` em upgrade, uninstall, reinstall e vínculo local.
- O teste de terminal ncurses confirmou gravação pelo botão Enter clicável.
- Servidores Herdr descartáveis confirmaram singleton, desativação, saída e
  reinício do servidor, troca de checkout e mudança de home Codex.
- A ação `auto-monitor` foi conferida por consulta ao registro local do Herdr.
  Essa consulta não iniciou a automação nem acessou contas reais.
- A automação começa desativada. A troca com contas reais fica para o teste
  voluntário do usuário ao habilitar `p`; não foi executada nesta validação.
- Publicação preparada como 0.6.0 após aprovação do usuário, seguindo o pipeline
  de commit, push, tag e release definido em `AGENTS.md`.

## 12. Correção de atraso de detecção — 2026-11-30

O usuário relatou outra WSL: configurou 15% restantes, os chats chegaram ao limite
e a troca concluiu aproximadamente um minuto depois. O acesso SSH à WSL exigia
autenticação; não houve inspeção de suas contas nem comprovação de qual etapa
causou o atraso real. Um relógio fictício reproduziu a limitação local: leitura
inicial com 20% restantes, conta esgotada aos 30 segundos, decisões `healthy` até
120 segundos e tentativa de troca somente aos 121 segundos.

A consulta mais frequente da conta ativa foi implementada como correção segura,
com cache compartilhado e sem inscrever o plugin nas conversas. Eventos nativos
foram investigados, mas o Codex rust-v0.167.0 encaminha `account/rateLimits/updated`
por `ThreadScopedOutgoingMessageSender`, limitado aos clientes inscritos no chat.
Não há garantia de entrega a um observador independente; `account/rateLimits/read`
também faz requisição ao backend e não é uma leitura passiva garantida de cache.

Mudanças desta correção:

- Conta ativa consultada a cada 15 segundos, mantendo o TTL configurado se menor.
- Reservas reutilizam dados válidos e são consultadas quando necessário, sob o
  TTL/cooldown existentes; o monitor não espera reservas quando a atual está saudável.
- Detecção registrada antes de aguardar novas leituras de candidatas.
- Horários de detecção, início da troca, início da recarga e término registrados
  no estado privado; preservar `last_attempts.codex` após checks saudáveis posteriores.
- Estado de Force manual permanece visível e nenhum temporário é fechado sem o
  consentimento que já era exigido. A recarga mantém sua espera e rollback normais.
- A versão carregada ao iniciar o monitor fica registrada em `worker.version`.

Regressões adicionais em `tests/test_auto_change.py` verificam resposta ao limiar
antes de vencer o TTL normal, cache das reservas, ausência de leituras extras em
ticks, 429, candidata lenta, horários, falha na recarga e preservação do aviso Force.
Não há promessa de trocar antes do esgotamento em toda carga de trabalho, nem de
retomar automaticamente uma tarefa que já parou por falta de limite.

Correção preparada para publicação como 0.6.1 após aprovação explícita do usuário.
A suíte completa, os testes de ciclo de vida do monitor e a instalação/atualização
isolada foram executados com dados fictícios, sem consultar contas da WSL.
