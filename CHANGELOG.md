# Changelog

Todas as mudanças relevantes do PodFlow são registradas aqui.
O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto usa
[versionamento semântico](https://semver.org/lang/pt-BR/).

## [0.13.1] - 2026-12-25

- **Estudos → Inglês**: cada anotação e flashcard separa o original da tradução, com o podcast e os controles em outra linha. Clique no horário para ouvir o áudio ou expanda a anotação para ler o texto completo, o vocabulário e as dicas.
- A mudança de apresentação preserva o caderno, os cartões, o histórico de respostas e as datas de revisão. Uma busca pendente não tenta mais acessar o banco depois de fechar a tela.

## [0.13.0] - 2026-12-25

- **Estudar frase** reúne o áudio do trecho, o original, a tradução, a explicação e a dica de uso. Quando há vocabulário, escolha as palavras, expressões ou a frase completa para os flashcards. Adicionar cartões preserva as revisões anteriores.
- A transcrição ao vivo reconhece continuações nas divisas dos blocos e separa falas após pausas. A leitura também corrige fragmentos identificáveis no cache, sem apagar o histórico ou retranscrever episódios.
- O destaque preserva o texto mesmo com horários parciais por palavra e desaparece entre falas. Quando faltam horários, as estimativas respeitam a duração do áudio enviado.
- Avançar ou voltar não cancela mais a transcrição do próprio destino. Uma extração interrompida por tempo limite não fica marcada como concluída.

## [0.12.0] - 2026-12-24

- Na tela **Em Reprodução → Transcrição e Estudo**, selecione **Modo leitura** para ampliar o texto. A frase em destaque acompanha o áudio e os controles de reprodução ficam sempre à vista.
- Ajuste o texto com **A−** e **A+**. O PodFlow guarda o tamanho neste dispositivo e mantém o painel original como padrão.
- Role para rever uma frase e use **Acompanhar áudio** para retomar a leitura sincronizada. **Voltar ao player** preserva a busca, a tradução bilíngue, a repetição e a posição do áudio.

## [0.11.0] - 2026-12-21

- Os cartões aproveitam o espaço da janela e mantêm o progresso e as opções de resposta à vista.
- Ouça palavras e frases em inglês no treino ou na lista de cartões. A pronúncia funciona localmente com uma voz instalada.
- O filtro **Para reforçar** reúne os cartões avaliados pela última vez como **De novo** ou **Difícil**.
- A aba **Rotina** mostra o andamento do pedido, a sugestão salva, a comparação com o limite atual e eventuais falhas.

## [0.10.2] - 2026-12-21

- O Mac recompila o executável quando necessário e verifica diariamente as dependências do PodFlow no Homebrew. A manutenção aguarda o fechamento do app e preserva o acesso ao Chaves.

## [0.10.1] - 2026-12-21

- No Mac, a barra lateral acomoda os controles nativos e se adapta à altura da janela. O reprodutor usa o modo compacto em janelas menores.
- As capas levam em conta a escala da tela antes do primeiro carregamento. O indicador de reprodução reduz o número de redesenhos.
- A instalação pessoal pareada pode enviar automaticamente novas versões do Linux ao Mac pelo Tailscale. O Mac valida o pacote antes de ativá-lo na próxima abertura.

## [0.10.0] - 2026-12-20

### Adicionado

- **Estudos → Inglês** na barra lateral reúne o painel do dia, o histórico dos últimos 7 dias e as abas **Caderno**, **Flashcards** e **Rotina**. Os atalhos para o treino no menu principal e na transcrição continuam disponíveis.
- **Busca e filtros**: encontre uma expressão ou uma palavra no verso dos cartões, escolha um podcast e filtre os cartões por estado.
- **Ouvir a partir daqui** nos detalhes da anotação inicia a reprodução do episódio no instante da frase.
- **Prática livre** para estudar uma anotação, um cartão ou os cartões filtrados em ordem aleatória, sem alterar a agenda. **Começar treino** abre diretamente a revisão espaçada do dia.
- **Exportar para o Anki** salva os cartões filtrados em um arquivo TSV local para importar no Anki Desktop. Inclui respostas, dicas e contexto, sem histórico de revisões nem sincronização.

## [0.9.0] - 2026-12-20

### Adicionado

- **Treinar com flashcards** no menu principal e no Caderno de estudos da transcrição. A revisão diária reúne notas antigas e novas de todos os episódios, com o trecho original e as explicações disponíveis.
- **Repetição espaçada local**: revele a resposta e escolha **De novo**, **Difícil**, **Bom** ou **Fácil** para ajustar o intervalo até a próxima revisão. O limite diário de cartões novos vai de 1 a 30, com 5 por padrão.
- **IA opcional**: **Criar com IA** envia ao OpenRouter apenas os trechos de até 5 notas ainda não estudadas por vez para extrair termos e expressões com seus significados. **Sugerir rotina** envia apenas as contagens do treino. Ambas as opções usam sua própria chave e podem gerar custos.

## [0.8.0] - 2026-12-02

### Adicionado

- Interface em português do Brasil, inglês e espanhol, com seleção em **Preferências → Geral** e detecção do idioma do sistema.
- Tradução de menus, preferências, mensagens, categorias, datas e metadados das lojas.
- Guias para configurar IA no OpenRouter, sincronizar podcasts e adicionar feeds RSS, com novas capturas de tela.

## [0.7.2] - 2026-12-01

### Melhorado

- No modo **Bilíngue**, a tradução aparece logo abaixo de cada trecho curto de sentido, com o destaque das palavras sincronizado ao áudio.
- Traduções salvas continuam disponíveis enquanto os pares de trechos são preparados e adicionados ao cache.

## [0.7.1] - 2026-11-26

### Melhorado

- **Layout das Preferências (IA e Transcrição)**:
  - Diálogo de Preferências mais espaçoso (`760×680`, com redução adaptativa em telas estreitas).
  - Nomes curtos e limpos nos seletores de modelo e idioma, movendo as descrições para subtítulos dinâmicos abaixo de cada opção (sem cortes com reticências).
  - Link para chaves/créditos agrupado junto à conta OpenRouter e ícone padrão `dialog-password-symbolic`.
- **Painel de Transcrição sincronizada e fluidez de leitura**:
  - Largura e altura fixas confortáveis no desktop (`460×540`) com `Adw.Clamp` e `propagate_natural_width=False`, evitando qualquer variação de tamanho durante a transcrição.
  - Rolagem animada suave (`Adw.TimedAnimation`, 320 ms) e polling de posição mais responsivo (`100 ms`).
  - Atualização incremental dos novos blocos sem reconstruir a lista nem resetar a rolagem, destaque progressivo palavra a palavra sem quebra de linha e frases passadas suavemente esmaecidas.
  - Quebra automática de segmentos STT longos em frases naturais usando os *timestamps* por palavra, além de acompanhamento intra-bloco linha a linha via `Pango.Layout` para blocos altos.
  - *Look-ahead* inteligente (só pré-busca o próximo bloco após 45% do atual) e selo claro **“IA pausada”** quando a transcrição progressiva é pausada.

## [0.7.0] - 2026-11-26

### Adicionado

- **Transcrições nativas gratuitas (`Podcasting 2.0`)**:
  - Leitura automática da tag `<podcast:transcript>` em feeds RSS (priorizando legendas cronometradas WebVTT, SRT e JSON) com cache permanente no banco SQLite local — funciona gratuitamente sem precisar de chave de IA.
- **Integração opcional com OpenRouter (BYOK — cada usuário com sua própria chave)**:
  - Nova aba **Preferências → IA e Transcrição**, totalmente opcional e sem impacto para quem não configurar chave.
  - Conexão em 1 clique pelo navegador via **OAuth PKCE** ou colagem manual da chave de API (`sk-or-v1-…`), armazenada com segurança no chaveiro do GNOME (`libsecret`) com fallback em arquivo privado (`0600`).
  - Seleção de modelos de transcrição (`MAI-Transcribe 2`, `Deepgram Nova 3`, `Whisper Large v3 Turbo`, `Whisper 1`, `Scribe v2` ou modelo personalizado) e modelos de estudo/tradução, idioma do áudio/tradução, verificação de saldo/limite da chave e medidor de consumo estimado.
- **Transcrição progressiva ao vivo via GStreamer + OpenRouter**:
  - Extração nativa de blocos de áudio WAV 16 kHz mono pelo próprio GStreamer (sem novas dependências externas), transcrevendo janelas curtas à frente da reprodução e salvando em cache para nunca cobrar duas vezes pelo mesmo trecho.
- **Painel de Transcrição sincronizado e Modo Estudo de Idiomas na tela Em Reprodução**:
  - Destaque sincronizado em tempo real da frase ativa e da palavra falada, com rolagem automática inteligente e clique em qualquer frase para pular direto para aquele segundo.
  - Botões **Repetir frase**, **Loop de frase** para treino intensivo de escuta/pronúncia e velocidade **`0,5×`** no menu de reprodução.
  - **Modo Bilíngue** com tradução em lotes exibida abaixo de cada frase (com cache local).
  - **Estudar expressão com IA**: popover contextual com tradução, vocabulário/expressões idiomáticas e dica de gramática, além de **Caderno de estudos** integrado e busca instantânea na transcrição.

## [0.6.4] - 2026-11-07

### Corrigido

- **Restauração de sessão e reprodução**:
  - Preserva a posição exata de reprodução ao fechar e reabrir o aplicativo, evitando que o progresso seja zerado no encerramento.
  - Mantém a tela "Em Execução" aberta ao reiniciar o aplicativo se ela estava ativa anteriormente.
- **Episódios novos na aba Início**:
  - Correção na listagem de episódios novos para incluir lançamentos não visualizados mesmo com datas de publicação anteriores, além de ampliar a janela de exibição para 30 dias e até 50 episódios.
- **Atualização da prateleira "Continuar Ouvindo"**:
  - Atualização do registro temporal (`last_played_at`) ao reproduzir episódios, garantindo que os últimos conteúdos ouvidos apareçam ordenados no topo.
  - Emissão de sinal reativo (`history-changed`) no salvamento de progresso e recarregamento automático ao retornar para a aba Início.

## [0.6.3] - 2026-11-06

### Corrigido

- **Ativação de ações nos menus de contexto (popovers)**:
  - Corrigido fechamento prematuro do popover que impedia a ativação das ações ao clicar nas opções do menu de contexto (como *Marcar como visto*, *Reproduzir mais recente*, etc.) nos cards de programas e nas linhas de episódios.
  - O desanexamento do popover (`p.unparent()`) agora ocorre de forma assíncrona via `GLib.idle_add`, permitindo que o GTK 4 despache a ação correspondente para a janela com sucesso.
  - Otimizada emissão de sinais em lote para evitar travamentos ao marcar programas com grande volume de episódios.

## [0.6.2] - 2026-11-05

### Corrigido

- **Indicador de episódio novo (ponto azul) e menu de contexto nos episódios**:
  - Adicionado suporte a clique com botão direito e toque longo diretamente nas linhas de episódios (`EpisodeRow`).
  - Adicionada opção *Marcar como visto* no menu de contexto do episódio quando ele é novo.
  - Atualização reativa imediata dos episódios em exibição (`EpisodeRow`, `LatestEpisodesView` e `PodcastDetailPage`) ao marcar podcasts ou episódios como vistos, com animação de dissolução do ponto azul sem necessidade de recarregar a tela.
  - Corrigida consulta SQL de episódios novos para considerar apenas podcasts seguidos, evitando falsos positivos em programas não inscritos.

## [0.6.1] - 2026-11-05

### Corrigido

- **Marcar podcast como visto no menu de contexto**: ao clicar com o botão direito em um
  card de programa e selecionar *Marcar como visto*, todos os episódios não ouvidos agora são
  efetivamente marcados como ouvidos e sincronizados com a conta conectada (gPodder/Nextcloud),
  além de limpar o selo de novidades e oferecer a opção de *Desfazer* via notificação.

## [0.6.0] - 2026-11-04

### Adicionado

- **Ponto azul de episódios novos** (inspirado no Apple Podcasts): episódios não ouvidos
  publicados depois da última visita ao programa ganham o indicador na cor de destaque, ao lado
  do título, em toda a lista de episódios.
- **Menu de contexto nos cards de programas**: botão direito no card da Biblioteca ou da
  prateleira "Seus Programas" (ou toque longo em touchscreens) abre *Reproduzir mais recente*,
  *Marcar como visto*, *Abrir programa* e *Deixar de seguir* — sem precisar abrir a página do
  programa.
- **Botão "Marcar tudo como visto"** na Biblioteca → Últimos Episódios: limpa os selos de
  novidade de todos os programas de uma vez, com botão *Desfazer* na notificação. Programas sem
  novidades escondem o botão.

### Alterado

- O ponto azul desaparece com uma animação suave de esmaecimento ao ouvir o episódio, em vez de
  sumir instantaneamente.

## [0.5.0] - 2026-10-29

### Adicionado

- **Tela de execução (“Em Reprodução”) no estilo do Apple Podcasts**: clicar na capa, no título
  ou em qualquer área livre da barra de reprodução abre a folha de execução em tela cheia
  (`Adw.BottomSheet`) com:
  - Fundo com degradê extraído da cor dominante da capa do episódio/programa;
  - Capa em destaque com animação suave de escala entre pausado e reproduzindo;
  - Data/temporada/número do episódio, título com letreiro deslizante, atalho para o programa e
    botão de favoritar (Salvos);
  - Barra de progresso com tempo decorrido e tempo restante (`-mm:ss`), controles grandes de
    −15 s, reproduzir/pausar e +30 s, e controle de volume dedicado;
  - Barra inferior de utilidades com velocidade de reprodução, timer de sono, **Notas do
    episódio** e fila **A Seguir** interativa (arrastar e soltar), adaptando-se entre painel
    lateral em janelas largas e visualização recolhível em janelas estreitas.

## [0.4.0] - 2026-10-23

Layout mais próximo do Apple Podcasts para macOS, guiado por engenharia reversa (REA) do
Podcasts.app do macOS 27: strings em pt-BR, tipos das telas e o catálogo de cores do app.

### Alterado

- **Navegação com os nomes da Apple**: Início, Novidades, Top Charts e Buscar; na Biblioteca,
  Podcasts, Salvos, Downloads, **Últimos Episódios** (nova) e Reproduções Recentes.
- **Conta no rodapé do menu lateral**, com avatar, usuário e serviço de sincronização (ou
  “Entrar”), como o botão de perfil da Apple; recolhido, fica só o avatar.
- **Episódios no formato da Apple**: a data, o título e o resumo vêm seguidos de uma cápsula
  de reprodução com a duração ou o tempo restante (e uma barrinha de progresso), uma onda
  animada enquanto o episódio toca e o menu “…” na mesma linha.
- **Prateleiras**: o título vira “Título ›” para ver tudo (as de gênero abrem o Top Charts da
  categoria) e as setas de rolagem flutuam sobre as bordas, aparecendo ao passar o mouse.
- **Página do podcast**: o botão de reprodução continua o episódio em andamento (“Continuar”)
  e há ordenação “Mais Recentes Primeiro” / “Mais Antigos Primeiro”, lembrada por podcast.
- A segunda linha do player usa o formato da Apple: “NerdCast — Terça-feira”.
- No modo claro, o roxo de destaque é o AccentColor do Apple Podcasts (#7224D8).

### Corrigido

- As regras `@media (prefers-color-scheme: dark)` do app (sombras das capas) passam a valer no
  GTK 4.20+, que avalia essas consultas por provedor de CSS.
- No Libadwaita com o tema Yaru (Ubuntu), textos e ícones de destaque voltam a usar o roxo do
  PodFlow em vez da cor de destaque do sistema.

## [0.3.0] - 2026-10-13

### Alterado

- **Barra de reprodução no estilo do Apple Podcasts**: títulos longos ficam parados no começo,
  deslizam até uma cópia do texto ocupar o lugar e param de novo, com as bordas esmaecendo em
  vez de cortar letras no meio. O título rola enquanto o episódio toca e descansa quando está
  pausado; passar o mouse rola mesmo pausado, e a dica mostra o título inteiro.
- O título e o programa ganham uma coluna de verdade: os controles ficam centralizados com uma
  fração fixa da largura e as laterais dividem o resto (antes o título ficava com ~120 px).
- A segunda linha mostra o programa e a data do episódio (“NerdCast · 25 de set.”), e clicar
  nos títulos abre o programa, como já acontecia com a capa.
- Em janelas médias, velocidade, timer de sono e volume vão para o menu ⋯ em vez de serem
  cortados pela borda; no celular a barra vira um mini player com o título ocupando o espaço livre.
- Menu lateral recolhível só com ícones (<kbd>Ctrl</kbd>+<kbd>B</kbd> ou <kbd>F9</kbd>), lembrado entre
  as sessões.
- Os programas seguidos são atualizados direto pelo feed RSS ao abrir o app e em segundo plano.

### Distribuição

- Versões publicadas daqui mesmo com `tools/release.sh` (testes, `.deb`, snap, Snap Store e
  release do GitHub); os workflows do GitHub Actions passam a ser só manuais.

## [0.2.0] - 2026-10-02

### Adicionado

- **Conta e sincronização**: programas seguidos e progresso dos episódios sincronizados com
  gpodder.net, Nextcloud (app GPodder Sync, com login pelo navegador) ou qualquer servidor
  compatível com o gPodder (oPodSync, mygpo). Funciona junto com AntennaPod, gPodder e Kasts.
- A senha da sincronização fica no chaveiro do sistema (libsecret / portal de segredos).
- Pacote **snap** (`core26` + extensão GNOME) para a Central de Aplicativos do Ubuntu, com
  workflow que publica na Snap Store.
- **Site do projeto** no GitHub Pages, com política de privacidade.
- Preferência “Cor de destaque”: roxo do PodFlow ou a cor do sistema.

### Alterado

- Novo ícone: gradiente roxo, com o símbolo de play entre ondas de transmissão.
- Cor de destaque roxa por padrão, combinando com o ícone.
- Metainfo com site, perguntas frequentes, guia de contribuição e notas da versão.
- O lançador encontra o app ao lado do executável (instalações relocadas, como o snap).
- `make` sem alvo não abre mais o app; use `make run`.

## [0.1.0] - 2026-10-02

Primeira versão pública. 🎉

### Adicionado

- **Explorar**: carrossel de destaques com cores extraídas das capas, “Destaques da Semana”,
  “Em Alta” e prateleiras por gênero (Notícias, Comédia, Tecnologia, Sociedade e Cultura,
  Negócios, True Crime, Ciência e Educação).
- **Rankings**: Top Podcasts e Top Episódios do Brasil (1 a 50) com filtro por categoria.
- **Ouvir Agora**: Continuar Ouvindo, fila A Seguir e novos episódios dos programas seguidos.
- **Biblioteca**: programas seguidos com selo de novidades, episódios salvos, downloads e histórico.
- **Página do programa**: cabeçalho imersivo, descrição expansível, filtros Todos / Não ouvidos /
  Baixados e lista completa de episódios (iTunes + feed RSS).
- **Player**: barra persistente com −15 s / +30 s, velocidade de 0,5× a 2,5× sem alterar o tom,
  timer de sono (15/30/45/60 min ou fim do episódio), volume e fila retrátil com arrastar e soltar.
- Integração com o GNOME: controles de mídia e teclas multimídia (MPRIS v2), bloqueio de
  suspensão durante a reprodução, tema claro/escuro automático e notificações de download.
- Funcionamento offline: catálogo pré-instalado com 12 podcasts brasileiros, cache de rankings
  e capas, downloads de episódios.
- Busca no catálogo da Apple e adição de podcasts por URL de feed RSS.
- Pacotes `.deb` (Ubuntu 26.04+) e Flatpak (GNOME 50) gerados automaticamente no GitHub Actions.

[0.10.0]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.10.0
[0.9.0]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.9.0
[0.8.0]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.8.0
[0.7.2]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.7.2
[0.5.0]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.5.0
[0.4.0]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.4.0
[0.3.0]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.3.0
[0.2.0]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.2.0
[0.1.0]: https://github.com/EuVinicios/Linux-Podcast/releases/tag/v0.1.0
