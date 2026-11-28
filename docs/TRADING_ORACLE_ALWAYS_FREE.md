# Oracle Cloud Always Free — Trading PRO 6.0.0

## Custo e escopo

Use uma conta Free Tier sem upgrade, região home e recursos marcados Always Free. VM.Standard.A1.Flex, 1 OCPU, 6 GB RAM, volume de boot de 50 GB, imagem Ubuntu 24.04 ARM64 se oferecida como elegível. Verifique a cota agregada e a disponibilidade no console. Não substitua por recursos pagos, não crie balanceador, NAT gateway ou IP reservado adicional. A Oracle pode recuperar instâncias ociosas; não tente contornar suas políticas. Se não houver capacidade, pare. Sem garantia de disponibilidade 24h.

## Pré-requisitos

1. Criar a VM no console com chave SSH pública; guardar chave privada apenas no computador do proprietário. Permitir TCP 22 somente do IP do proprietário; não abrir a porta 8080. Confirmar que a VM está marcada Always Free e que o custo estimado é zero. 
2. Instalar Git, Docker Engine e o plugin Docker Compose a partir das instruções oficiais Ubuntu/ARM64. O build ARM64 precisa ser validado; dependências multimídia podem exigir ajustes. Usar a revisão aprovada do PR #9.
3. Clonar o repositório para /opt/renda-digital-ia e selecionar a branch feature/trading-market-integrity enquanto o PR não for integrado. Se privado, usar credencial de leitura autorizada e não embuti-la na URL. Confirmar os testes da revisão atual.
4. No diretório deploy/oracle, copiar .env.example para .env e restringir a permissão a 600. Informar ADMIN_EMAIL, gerar ADMIN_PASSWORD exclusiva (mínimo 12 caracteres) e SECRET_KEY aleatória (mínimo 32 caracteres) localmente; por exemplo, openssl rand -hex 32. Não usar segredos antigos nem enviá-los pelo chat. Não versionar .env. 
5. Validar a configuração com docker compose config --quiet, depois docker compose build e docker compose up -d. Aguardar docker compose ps mostrar healthy. Validar curl --fail http://127.0.0.1:8080/trading-pro/ping. O marcador esperado é 6.0.0 / PAPER_ONLY.

## Acesso privado

Do computador do proprietário: ssh -N -L 8080:127.0.0.1:8080 ubuntu@IP_PUBLICO_DA_VM (usar o usuário da imagem e -i se necessário). Abrir http://localhost:8080/trading-pro/backtest com o túnel aberto. O painel não exige domínio pago e não é exposto à rede pública. A VM e o agendador podem funcionar sem o túnel; acesso remoto pelo navegador exige o túnel. Se desejar acesso público posteriormente, configurar HTTPS e revisar autenticação antes de abrir portas.

## Dados e validação

O volume Docker trading_data fica no disco da VM e não é apagado por docker compose down sem -v. Não usar down -v. Não remover VM ou volume de boot sem backup. Backup SQLite consistente (com SQLite backup API) e cópia dos arquivos do volume para armazenamento local seguro fora da VM são necessários. Se houver backup original do RunSite, restaurar antes do primeiro boot com contêiner parado, após revisar integridade e schema; não presumir recuperação. Sem backup, a instalação inicia com banco vazio. O caminho persistente dentro do contêiner é /data/storage/renda_digital_ia.db.

Criar checkpoint de persistência pelo painel e verificar após restart. Testar os dados públicos da Binance a partir da VM (sem chave de negociação); se a API estiver indisponível ou restrita, não executar entradas. Criar carteira de R$50 fictícios no painel, habilitar manualmente e testar um ciclo. Nenhuma ordem real.

## Agendamento local (sem GitHub Actions de produção)

Somente após validação e opt-in, instalar os dois arquivos trading-forward.service e trading-forward.timer em /etc/systemd/system, executar sudo systemctl daemon-reload e sudo systemctl enable --now trading-forward.timer. Não executar simultaneamente o cron HTTP; ambos os endpoints de cron estão desativados no Compose. O timer dispara no minuto 20 de cada hora UTC; usa docker compose exec no mesmo contêiner e volume, uma carteira por ciclo, sem expor segredo de cron. Conferir sudo systemctl list-timers trading-forward.timer e sudo journalctl -u trading-forward.service -n 50. Confirmar no painel que um ciclo realmente foi registrado. Para interromper: sudo systemctl disable --now trading-forward.timer e pausar a carteira. Horários não são garantidos quando a VM está desligada, recuperada ou sem rede.

## Limitações

A configuração é preparada no GitHub, não provisiona recursos OCI. Não é uma validação em VM real. Testar imagem ARM64, acesso, persistência e scheduler antes de considerar o deployment concluído. Banca pequena pode não permitir nenhuma entrada dentro das regras de risco. Sem comprovação de rentabilidade.
