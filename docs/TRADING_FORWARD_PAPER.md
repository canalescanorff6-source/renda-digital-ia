# Autonomous Paper Trading PRO

Esta carteira isolada é exclusivamente fictícia. Não usa chaves nem endpoints de ordem real.

1. Após aprovação do PR, instalar dependências e executar `python -m unittest discover -s tests -v`.
2. Publicar em ambiente de teste com DATABASE_PATH em volume persistente, SECRET_KEY exclusiva e autenticação configurada. Fazer backup e confirmar persistência após reinício.
3. Em /trading-pro/backtest, criar carteira com R$ 50 fictícios e habilitar ciclos explicitamente. A criação não altera contas antigas; não existe reset automático.
4. Testar um ciclo manual. Para operação sem navegador, configurar agendador externo no MESMO ambiente e volume SQLite: `python -m flask --app app trading-forward-tick --limit 3`, por exemplo a cada hora. Impedir sobreposição de processos no agendador; verificar logs, tempo limite e disponibilidade de rede. Nenhum agendamento é iniciado pela aplicação.
5. Conferir registros, patrimônio, ausência de duplicidade e bloqueios. A ausência de entradas pode ser o resultado correto para capital insuficiente.

A execução usa preços públicos observados durante o ciclo, não preços de fechamento garantidos nem execução real. Os stops são amostrados, não garantidos; pausas congelam todo o simulador, incluindo stops. Falhas da fonte de preços impedem o ciclo. Falhas de evidência impedem novas entradas; saídas continuam se os preços forem válidos. A referência BRL usa a última taxa disponível. Filtros de quantidade, liquidez e spread real não são totalmente reproduzidos. Não há comprovação de rentabilidade. 
