<div align="center">

<img src="data/icons/hicolor/scalable/apps/io.github.euvinicios.PodFlow.svg" width="128" alt="Ícone do PodFlow">

# PodFlow

**Podcasts para o GNOME, com os rankings e as novidades do Brasil.**

App nativo para Linux feito com GTK 4, Libadwaita e GStreamer, inspirado na curadoria do
Apple Podcasts Brasil ([/charts](https://podcasts.apple.com/br/charts) e
[/new](https://podcasts.apple.com/br/new)) e adaptado às diretrizes de design do GNOME.

**[Site](https://euvinicios.github.io/PodFlow/)** ·
**[Baixar](https://github.com/EuVinicios/PodFlow/releases/latest)** ·
**[Relatar um problema](https://github.com/EuVinicios/PodFlow/issues)**

[![CI](https://github.com/EuVinicios/PodFlow/actions/workflows/ci.yml/badge.svg)](https://github.com/EuVinicios/PodFlow/actions/workflows/ci.yml)
[![Snap](https://github.com/EuVinicios/PodFlow/actions/workflows/snap.yml/badge.svg)](https://github.com/EuVinicios/PodFlow/actions/workflows/snap.yml)
[![Release](https://img.shields.io/github/v/release/EuVinicios/PodFlow?label=download)](https://github.com/EuVinicios/PodFlow/releases/latest)
[![Licença: GPL v3+](https://img.shields.io/badge/licen%C3%A7a-GPL--3.0--or--later-blue)](LICENSE)

<img src="data/screenshots/explore.png" alt="Tela Novidades do PodFlow" width="860">

</div>

## Recursos

- **Novidades**: carrossel de destaques com a cor de cada capa, “Destaques da Semana”, “Em Alta” e
  prateleiras por gênero (Notícias, Comédia, Tecnologia, Sociedade e Cultura, Negócios,
  True Crime, Ciência e Educação).
- **Top Charts**: Top Podcasts e Top Episódios do Brasil, de 1 a 50, com filtro por categoria.
- **Início**: Continuar Ouvindo (com barra de progresso), fila **A Seguir** e episódios novos
  dos programas que você segue.
- **Biblioteca**: podcasts seguidos com selo de novidades, episódios salvos, downloads,
  últimos episódios e reproduções recentes.
- **Transcrição e estudo de idiomas**: acompanhe transcrições cronometradas de feeds RSS,
  busque palavras e repita frases. Com sua própria chave do OpenRouter, você também pode
  gerar transcrições ao vivo, ver traduções frase a frase e salvar expressões no caderno
  de estudos. O OpenRouter pode cobrar pelo uso.
- **Estudos → Inglês**: encontre expressões de todos os episódios e revise com flashcards
  no contexto em que as ouviu. Escolha entre repetição espaçada e prática livre, sem precisar
  de IA para revisar, ou exporte os cartões para o Anki Desktop.
- **Página do programa**: cabeçalho imersivo, botão que continua o episódio em andamento,
  descrição com “Ver mais”, filtros Todos / Não ouvidos / Baixados e ordem dos episódios.
- **Player sempre à mão**: −15 s / +30 s, velocidade de 0,5× a 2,5× **sem alterar o tom da voz**,
  timer de sono (15/30/45/60 min ou fim do episódio), volume e fila retrátil com arrastar e soltar.
- **Conta e sincronização** (opcional): programas seguidos e progresso dos episódios em todos
  os seus aparelhos, com **gpodder.net**, **Nextcloud** (app GPodder Sync, login pelo navegador)
  ou um servidor próprio compatível com o gPodder. Conversa com AntennaPod, gPodder e Kasts, e a
  senha fica no chaveiro do sistema.
- **Integrado ao GNOME**: controles de mídia do GNOME Shell e teclas multimídia (MPRIS v2),
  bloqueio da suspensão enquanto toca, tema claro/escuro automático e notificações.
- **Offline-first**: abre com um catálogo de 12 podcasts brasileiros já na biblioteca; rankings,
  capas e episódios ficam em cache e os episódios podem ser baixados para ouvir sem internet.
- Busca no catálogo da Apple e adição de qualquer podcast pelo endereço do **feed RSS**.

| Programa | Top Charts | Início |
|:---:|:---:|:---:|
| <img src="data/screenshots/podcast.png" width="280" alt="Página do programa"> | <img src="data/screenshots/charts.png" width="280" alt="Top Charts"> | <img src="data/screenshots/listen-now.png" width="280" alt="Início"> |
| **Modo Bilíngue** | **Sincronização** | **Celular / janela estreita** |
| <img src="data/screenshots/study.png" width="280" alt="Transcrição com tradução frase a frase"> | <img src="data/screenshots/sync.png" width="280" alt="Sincronização"> | <img src="data/screenshots/narrow-podcast.png" width="120" alt="Layout estreito"> |

## Idiomas e guia de uso

O PodFlow está disponível em português do Brasil, inglês e espanhol. Ele acompanha o
idioma do sistema quando há uma tradução disponível e usa português do Brasil nos demais
casos. Para escolher, abra **Preferências → Geral → Idioma da interface** e reabra o app.

O site mostra como [configurar IA e transcrição](https://euvinicios.github.io/PodFlow/#guia-ia),
[estudar inglês com podcasts](https://euvinicios.github.io/PodFlow/#guia-ingles),
[treinar com flashcards](https://euvinicios.github.io/PodFlow/#guia-flashcards),
[sincronizar seus podcasts](https://euvinicios.github.io/PodFlow/#guia-sync) e
[adicionar um podcast pelo feed RSS](https://euvinicios.github.io/PodFlow/#guia-rss).

### Estudar frase · 0.13.1

Na transcrição, clique no dicionário ao lado da frase. Use o botão com o horário para
ouvir o trecho. Veja a tradução, a explicação em contexto e as dicas de uso disponíveis.
Se houver vocabulário, marque as expressões ou **Frase completa** e escolha **Salvar no caderno**.
Depois, você pode adicionar cartões sem perder o histórico das revisões. Para levar os cartões
ao Anki, use a exportação manual em **Estudos → Inglês → Flashcards**.

<img src="data/screenshots/study-dialog.png" width="780" alt="Janela Estudar frase com tradução, dica e escolha dos flashcards">

### Modo leitura

Abra **Em Reprodução → Transcrição e Estudo** e clique em **Modo leitura**.
O texto passa a ocupar o centro da janela e os controles de áudio ficam à vista.
Escolha entre cinco tamanhos com **A−** e **A+**. A escolha fica salva neste dispositivo.

Clique na frase para ouvi-la de novo. Ative **Bilíngue** para ler a tradução ou
role a transcrição para rever um trecho. Clique em **Acompanhar áudio** para
retomar a rolagem sincronizada. **Voltar ao player** restaura a visualização
padrão sem interromper a reprodução.

<img src="data/screenshots/reading.png" width="800" alt="Modo leitura com a frase em destaque, tradução e controles de áudio">

### Estudar inglês com podcasts

Na transcrição, abra o dicionário de uma frase e escolha **Salvar no caderno**. O PodFlow cria
cartões localmente a partir das notas antigas e novas, com as traduções e explicações disponíveis.

Abra **Estudos → Inglês** na barra lateral para ver o painel do dia e o histórico dos últimos
7 dias. As três abas reúnem suas notas, os cartões e os ajustes de treino:

- **Caderno**: encontre as expressões salvas em todos os episódios ou filtre por podcast.
  Clique no horário para ouvir o trecho. Expanda a anotação para ver a frase completa,
  o vocabulário e as dicas. A tradução aparece logo abaixo do original.
- **Flashcards**: busque uma expressão ou o texto do verso e filtre por podcast e estado.
  **Prática livre** embaralha os cartões filtrados sem mudar a agenda de revisão.
  Também dá para praticar uma única anotação ou um cartão específico.
  **Para reforçar** filtra os cartões avaliados pela última vez como **De novo** ou **Difícil**.
- **Rotina**: escolha quantos cartões novos estudar por dia (**1 a 30**, com **5** por padrão).
  As revisões vêm primeiro e não contam para o limite.
  **Ouvir ao abrir cada cartão** ativa a pronúncia automática neste dispositivo.

<img src="data/screenshots/english-light.png" width="640" alt="Área Inglês com painel do dia e histórico dos últimos 7 dias">

Em **Flashcards**, clique em **Exportar para o Anki** e importe o arquivo TSV no **Anki Desktop**.
Confira se o separador é a tabulação, o HTML está ativado e as colunas correspondem à frente e ao
verso. O arquivo local contém os cartões filtrados com respostas, dicas disponíveis e contexto,
sem o histórico de revisões. Não há sincronização com o Anki.

#### Revisão espaçada

Em **Inglês**, clique em **Começar treino** para ir direto à revisão do dia. Você também pode
escolher **Treinar com flashcards** no menu principal ou no **Caderno de estudos** da transcrição.
Tente lembrar o significado e clique em **Mostrar resposta**. Escolha **De novo**, **Difícil**,
**Bom** ou **Fácil** para ajustar o intervalo até a próxima revisão daquele cartão.
Use **Espaço** para revelar a resposta e **1** a **4** para avaliar.

**Ouvir** (tecla **R**) lê o termo em inglês e **Devagar** (tecla **D**) repete em ritmo mais lento.
**Frase** lê o contexto quando ele difere da frente e do verso. O áudio é sintetizado no dispositivo
e o podcast fica mais baixo durante a pronúncia. Para ouvir a gravação original, use **Ouvir a partir
daqui** no caderno.

No macOS, a pronúncia usa a voz Samantha. Para instalar a voz neural [Lessac](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/lessac/medium)
do [Piper](https://pypi.org/project/piper-tts/) na instalação pessoal do Linux, execute
`tools/install-study-voice.sh` com `uv` e `curl` disponíveis. Sem o Piper, a instalação Linux
procura `espeak-ng` ou `espeak`. A síntese funciona offline após a instalação da voz.

<img src="data/screenshots/flashcards-light.png" width="640" alt="Revisão de uma expressão no contexto do episódio">

Na aba **Rotina**, duas opções usam sua própria chave do OpenRouter e podem gerar custos:

- **Criar com IA** envia apenas os trechos de até 5 notas por vez, antes da primeira revisão,
  para identificar palavras ou expressões e explicar o que significam naquele contexto.
- **Sugerir rotina** envia apenas as contagens do treino, sem o texto das notas. Você decide
  se quer aplicar o limite sugerido. O plano fica salvo na aba, mesmo quando o limite sugerido
  coincide com o atual. O horário é uma orientação e não cria um alarme.

## Instalação

### macOS com Apple Silicon

O [guia do Mac](docs/macos.md) explica a instalação pessoal pelo Tailscale,
a configuração do Chaves, os dados compartilhados e a atualização a partir do Linux.

### Central de Aplicativos do Ubuntu (snap)

Procure por **PodFlow** na Central de Aplicativos ou instale pelo terminal:

```bash
sudo snap install podflow
sudo snap connect podflow:password-manager-service   # opcional: acesso ao chaveiro do sistema
```

> A publicação na Snap Store está descrita em
> [`docs/publicar-na-central-de-apps.md`](docs/publicar-na-central-de-apps.md).

### Ubuntu 26.04 LTS (pacote `.deb`)

O `.deb` usa o GTK, a Libadwaita e o GStreamer do próprio sistema.

1. Baixe o pacote `podflow_*_all.deb` na página de
   [**Releases**](https://github.com/EuVinicios/PodFlow/releases/latest).
2. Instale pelo terminal, na pasta do download:

   ```bash
   sudo apt install ./podflow_*_all.deb
   ```

3. Abra **PodFlow** no menu de aplicativos.

Requer Ubuntu 26.04 ou mais recente (GNOME 50: GTK ≥ 4.20 e Libadwaita ≥ 1.9).
Para remover: `sudo apt remove podflow`.

### Outras distribuições (Flatpak)

Baixe o [Flatpak para x86-64](https://github.com/EuVinicios/PodFlow/releases/latest/download/PodFlow-x86_64.flatpak) e abra o arquivo no GNOME Software com suporte a Flatpak. Para instalar no terminal, execute na pasta do download:

```bash
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user ./PodFlow-x86_64.flatpak
```

Para compilar a partir do código-fonte, instale `flatpak-builder` e o SDK do GNOME 50:

```bash
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user flathub org.gnome.Platform//50 org.gnome.Sdk//50
git clone https://github.com/EuVinicios/PodFlow.git && cd PodFlow
make flatpak
flatpak run io.github.euvinicios.PodFlow
```

### A partir do código-fonte

```bash
sudo apt install git make python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-graphene-1.0 \
  gir1.2-gstreamer-1.0 gir1.2-gst-plugins-base-1.0 gstreamer1.0-plugins-good gstreamer1.0-libav
git clone https://github.com/EuVinicios/PodFlow.git
cd PodFlow
make run                  # ou: python3 -m src
sudo make install         # opcional: instala em /usr/local
```

## Atalhos de teclado

| Ação | Atalho |
|---|---|
| Reproduzir / pausar | <kbd>Espaço</kbd> |
| Voltar 15 s / avançar 30 s | <kbd>Ctrl</kbd>+<kbd>←</kbd> / <kbd>Ctrl</kbd>+<kbd>→</kbd> |
| Próximo da fila | <kbd>Ctrl</kbd>+<kbd>N</kbd> |
| Mostrar A Seguir | <kbd>Ctrl</kbd>+<kbd>U</kbd> |
| Buscar | <kbd>Ctrl</kbd>+<kbd>F</kbd> |
| Atualizar | <kbd>Ctrl</kbd>+<kbd>R</kbd> |
| Mostrar a resposta durante o treino | <kbd>Espaço</kbd> |
| Avaliar o cartão: De novo / Difícil / Bom / Fácil | <kbd>1</kbd> / <kbd>2</kbd> / <kbd>3</kbd> / <kbd>4</kbd> |
| Todos os atalhos | <kbd>Ctrl</kbd>+<kbd>?</kbd> |

## Desenvolvimento

```text
src/
├── main.py, window.py        # Adw.Application, janela, navegação e breakpoints
├── api/                      # Apple charts, iTunes Search/Lookup, parser RSS, gPodder, OpenRouter
├── core/                     # SQLite, GStreamer (playbin3 + scaletempo), fila, MPRIS, downloads,
│                             # sincronização (SyncManager), chaveiro (libsecret), transcrição e revisões
├── ui/                       # barra lateral (AdwSidebar), telas, componentes e style.css
└── utils/                    # cache de capas, formatação pt-BR, cores, tarefas em segundo plano
tests/                        # unittest: parsers, banco, áudio, MPRIS, sync (servidor falso) e interface
tools/screenshots.py          # percorre as telas e gera capturas (também usado como teste)
tools/store_assets.py         # monta as imagens da página da Snap Store (data/store/)
snap/                         # snapcraft.yaml (core26 + extensão GNOME)
website/                      # site do projeto (GitHub Pages, HTML/CSS sem build)
build-aux/                    # lançador, empacotamento .deb, manifesto Flatpak e montagem do site
```

| Comando | O que faz |
|---|---|
| `make run` | roda direto do código-fonte |
| `make test` | testes (com `xvfb-run` e `dbus-run-session` quando disponíveis) |
| `make test-live` | testa as APIs da Apple de verdade |
| `make screenshots` | regenera as capturas em `data/screenshots/` |
| `make store-assets` | gera as imagens da Snap Store em `data/store/` (envie em snapcraft.io/podflow/listing) |
| `make deb` | gera `dist/podflow_<versão>_all.deb` |
| `make flatpak` | compila e instala o Flatpak localmente (requer `flatpak-builder`) |
| `make flatpak-bundle` | gera `dist/PodFlow-<arquitetura>.flatpak` com o SDK do GNOME 50 |
| `make snap` | gera o snap (requer `snapcraft` e LXD) |
| `make release` | valida, testa e gera o `.deb` e o snap em `dist/` |
| `make publish` | o mesmo, e envia o snap à Snap Store e cria a release no GitHub |
| `make website` | monta o site em `build/website/` |

O banco de dados, os downloads e o cache ficam no computador. O aplicativo acessa as APIs
públicas da Apple e os servidores dos podcasts. Se ativar a sincronização ou os recursos
de IA, o PodFlow também se comunica com o servidor escolhido ou com o OpenRouter.
Veja a [política de privacidade](https://euvinicios.github.io/PodFlow/privacidade.html).

### Publicando uma versão

As versões são geradas e publicadas a partir desta máquina (os workflows do GitHub Actions
ficaram só manuais):

1. Atualize `VERSION` em `src/config.py`, o `CHANGELOG.md` e o `<releases>` do metainfo
   (`make validate` confere) e leve tudo para a `main`.
2. `make publish` (ou `tools/release.sh --publish --channel candidate` para testar antes): roda
   os testes, gera o `.deb` e o snap, envia o snap à Snap Store e cria a release `v<versão>`
   no GitHub com o `.deb`, o snap e o `SHA256SUMS`.
3. Para distribuir o Flatpak, gere o pacote com `make flatpak-bundle`, anexe-o à release e
   inclua seu SHA-256 no arquivo `SHA256SUMS`.
4. Para atualizar o PodFlow instalado do código-fonte na sua conta:
   `make install PREFIX=~/.local`.

O passo a passo da loja (conta, LXD, Snapcraft) está em
[`docs/publicar-na-central-de-apps.md`](docs/publicar-na-central-de-apps.md).

### Site

O site fica em `website/` (HTML e CSS puros, sem dependências) e é publicado de graça pelo
GitHub Pages ([workflow](.github/workflows/pages.yml), hoje disparado manualmente). Na primeira vez,
ative em **Settings → Pages → Source: GitHub Actions**. Para ver localmente:
`make website && python3 -m http.server -d build/website`.

## Fontes de dados

| Seção | Endpoint |
|---|---|
| Sincronização (opcional) | API v2 do gPodder (`/api/2/...`) ou `/index.php/apps/gpoddersync/...` (Nextcloud) |
| Top Podcasts / Top Episódios | `rss.marketingtools.apple.com/api/v2/br/podcasts/top/50/{podcasts,podcast-episodes}.json` |
| Rankings por gênero | `itunes.apple.com/br/rss/toppodcasts/limit=50/genre={id}/json` |
| Detalhes, episódios e busca | `itunes.apple.com/lookup` e `itunes.apple.com/search` |
| Histórico completo e notas | o feed RSS de cada podcast |
| Transcrições oficiais | arquivos indicados pelo feed RSS com `podcast:transcript` |
| Transcrição ao vivo, tradução, explicações, criação de cartões e sugestão de rotina com IA (opcionais) | OpenRouter |

Notas técnicas (verificadas em outubro de 2026):

- O host `rss.applemarketingtools.com` agora redireciona para `rss.marketingtools.apple.com`.
- A busca do iTunes ignora o parâmetro `genreId`, por isso as prateleiras por gênero usam os rankings
  por gênero.
- Os IDs antigos 1311 (Notícias) e 1315 (Ciência) foram substituídos por **1489** e **1533**.
- O *Café da Manhã* (Folha) é exclusivo do Spotify e não tem feed público. No catálogo inicial ele
  foi substituído pelo *Boletim Folha*.

## Aviso legal

O PodFlow é um projeto independente e **não é afiliado, patrocinado ou endossado pela Apple Inc.**
“Apple Podcasts” é marca registrada da Apple Inc. Nomes, capas e áudios dos podcasts pertencem aos
seus respectivos produtores e são exibidos a partir dos feeds públicos.

## Licença

[GPL-3.0-or-later](LICENSE) © 2026 EuVinicios.

---

<details>
<summary><b>English</b></summary>

PodFlow is a native GNOME podcast player with Brazilian charts, an Up Next queue, offline downloads,
playback speed controls, and transcripts from compatible RSS feeds. Open
[Study → English](https://euvinicios.github.io/PodFlow/guide.html#english) to search notes,
review [flashcards](https://euvinicios.github.io/PodFlow/guide.html#flashcards) with local
spaced repetition, practice without changing your schedule, or export cards to Anki Desktop.
Optional live transcription, translations, AI-generated cards, and routine suggestions
use your own OpenRouter API key and may incur charges. The interface is available in Brazilian
Portuguese, English, and Spanish.

Followed shows and episode progress can optionally be synced with gpodder.net, Nextcloud
(GPodder Sync) or any gPodder-compatible server, so it plays along with AntennaPod and Kasts.

Install it from the Ubuntu App Center (`sudo snap install podflow`) or, on Ubuntu 26.04+, with the
`.deb` (`sudo apt install ./podflow_*_all.deb`) from the
[Releases page](https://github.com/EuVinicios/PodFlow/releases/latest), which also has an x86-64
Flatpak bundle.
Website: <https://euvinicios.github.io/PodFlow/>.
Licensed under GPL-3.0-or-later. Not affiliated with Apple Inc.

</details>
