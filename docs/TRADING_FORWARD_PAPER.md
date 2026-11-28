# Autonomous Paper Trading PRO

Esta carteira isolada é exclusivamente fictícia. Não usa chaves nem endpoints de ordem real.

1. Após aprovação do PR, instalar dependências e executar `python -m unittest discover -s tests -v`.
2. Publicar em ambiente de teste com DATABASE_PATH em volume persistente, SECRET_KEY exclusiva e autenticação configurada. Fazer backup e confirmar persistência após reinício.
3. Em /trading-pro/backtest, criar carteira com R$ 50 fictícios e habilitar ciclos explicitamente. A criação não altera contas antigas; não existe reset automático.
4. Testar um ciclo manual. Para operação sem navegador, configurar agendador externo no MESMO ambiente e volume SQLite: `python -m flask --app app trading-forward-tick --limit 3`, por exemplo a cada hora. Impedir sobreposição de processos no agendador; verificar logs, tempo limite e disponibilidade de rede. Nenhum agendamento é iniciado pela aplicação.
5. Conferir registros, patrimônio, ausência de duplicidade e bloqueios. A ausência de entradas pode ser o resultado correto para capital insuficiente.

A execução usa preços públicos observados durante o ciclo, não preços de fechamento garantidos nem execução real. Os stops são amostrados, não garantidos; pausas congelam todo o simulador, incluindo stops. Falhas da fonte de preços impedem o ciclo. Falhas de evidência impedem novas entradas; saídas continuam se os preços forem válidos. A referência BRL usa a última taxa disponível. Filtros de quantidade, liquidez e spread real não são totalmente reproduzidos. Não há comprovação de rentabilidade. 

## RunSite — implantação controlada v6.0.0

- Não publicar até os pipelines verdes e confirmação do proprietário de disco persistente, backup, DATABASE_PATH, SECRET_KEY e senha administrativa existente. O workflow manual runsite-trading-pro-release.yml exige confirmação e RUNSITE_API_TOKEN em secret do GitHub. Verificar qual branch o serviço realmente publica.
- Verificar HTTPS e /trading-pro/ping retornando exatamente 6.0.0, PAPER_ONLY. Confirmar o checkpoint do banco antes/depois do redeploy. Executar consulta pública de mercado no ambiente hospedado.
- Para disparos pela API, configurar no servidor TRADING_FORWARD_CRON_ENABLED=1 e TRADING_FORWARD_CRON_SECRET (segredo aleatório exclusivo com pelo menos 32 caracteres), somente após validação de segurança. Configurar o mesmo segredo e TRADING_FORWARD_CRON_URL=https://<domínio>/internal/trading-pro/forward-cron nos Actions Repository secrets, nunca no código. O workflow trading-forward-schedule.yml dispara a cada hora, minuto 20 UTC, depois de integrado à branch padrão. A API usa o lease do agendador anterior, processa no máximo uma carteira habilitada por chamada e não envia ordens reais.
- Configurar timeout do servidor/proxy suficiente para as consultas históricas (o cliente limita a 210 segundos). Se a hospedagem não suportar a duração, usar o CLI em processo separado com mesmo volume, não os dois métodos simultaneamente. A execução horária é best-effort, não garantia de disponibilidade 24/7.
- Criar a carteira fictícia e habilitar os ciclos no painel. Confirmar um ciclo e seu registro após fechar o navegador; repetir a verificação em horários diferentes. Resultado "busy", "skipped" ou zero carteiras processadas não comprova operação contínua.
- Para desligar, pausar a carteira e definir TRADING_FORWARD_CRON_ENABLED=0. Não ativar negociação real. 
