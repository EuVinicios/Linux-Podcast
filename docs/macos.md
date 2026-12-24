# PodFlow no Mac e no Linux

A versão para Apple Silicon usa o mesmo código GTK 4, Libadwaita e GStreamer
do Linux. O executável arm64 integra o Dock, os controles de reprodução, o
Chaves e as notificações de download do macOS. Os atalhos com Ctrl também
aceitam ⌘. A assinatura local permite uso pessoal no Mac onde o app foi
compilado. A instalação depende das bibliotecas do Homebrew.

## Usar

Abra **PodFlow** em `~/Applications`. Em **Preferências → Sincronização**,
confira a hora da última sincronização ou escolha **Sincronizar agora**.
O aplicativo funciona offline com os dados que já estão no Mac. Para trocar
alterações, conecte os dois computadores ao Tailscale.

- Com o PodFlow aberto no Mac, a cada dois minutos e após mudanças, uma sessão
  SSH temporária encaminha o gPodder local do Linux e troca apenas as alterações
  do caderno, cartões, histórico de revisão, transcrições, traduções, salvos,
  fila e preferências compartilhadas. O Linux pode estar sem a janela aberta.
- O gPodder mantém assinaturas e reproduções. Cada computador tem seu próprio
  identificador. O encaminhamento usa apenas a interface local do Mac.
- O agente de usuário `io.github.euvinicios.PodFlow.media` verifica a cada dois
  minutos as posições recentes e os áudios concluídos, inclusive com a janela
  fechada. Um download recebido pode ser apagado localmente sem apagar o
  original. Desligar **Sincronizar automaticamente** no Mac interrompe também
  esse agente na próxima execução.
- A primeira instalação copia a biblioteca com o backup online do SQLite e
  verifica sua integridade. Antes do pareamento, o Linux guarda uma cópia em
  `~/.local/share/podflow/backups/pre-mac-*.db`. Os arquivos de áudio viajam
  separadamente. Capas podem ser baixadas novamente.
- A chave OpenRouter e a senha do gPodder vão pelo SSH diretamente para o Chaves
  no pareamento. Elas não fazem parte das trocas periódicas. Se trocar a chave
  depois, atualize os dois chaveiros. O custo de IA acumulado após o pareamento,
  o estado da janela e a navegação são locais. Algumas preferências entram em
  vigor ao reabrir o app.
- Se os dois lados editarem o mesmo ajuste offline, prevalece a edição com
  a data mais recente. Os cartões são identificados pela nota e pela frente.
  O histórico é combinado e a agenda com mais repetições tem prioridade.

## Instalar ou atualizar a partir do Linux

Este instalador é para **um par** com PodFlow instalado no perfil do usuário
Linux, gPodder em `localhost:8055` e credenciais configuradas. Ele exige SSH
por chave nos dois sentidos com os hosts já conhecidos, Tailscale, Homebrew
em `/opt/homebrew` e as ferramentas de linha de comando da Apple. Mantenha
a sessão do usuário aberta no Mac. O instalador não habilita serviços SSH nem
expõe o gPodder na rede.

Na raiz do projeto, para instalar a versão do código local em ambos os computadores,
substitua o usuário e o endereço pelo destino Tailscale correspondente.

```bash
tools/deploy-macos.sh usuario@100.64.0.10
```

Na primeira instalação, o comando compila o executável arm64, verifica sua
assinatura local, configura o pareamento e ativa as atualizações automáticas.
A biblioteca do Mac fica separada das versões do programa.

## Atualizações automáticas

Ao concluir uma instalação com `make install PREFIX="$HOME/.local"`, o Linux
inicia o envio pelo Tailscale. O serviço verifica os arquivos instalados e
também reconhece correções com o mesmo número de versão. Edições no repositório,
pacotes Snap, Flatpak e instalações em outros prefixos ficam fora desse fluxo.
Se o Mac estiver indisponível, há uma nova tentativa a cada três minutos enquanto
o gerenciador de serviços do usuário Linux estiver ativo. Sem alterações pendentes,
o temporizador não abre conexão com o Mac.

O Linux envia o código, estilos, traduções, ícones, fontes do executável
e a lista de dependências. O envio usa SSH com a chave do host verificada.
A confirmação no Linux significa que o Mac recebeu o pacote. O agente
`io.github.euvinicios.PodFlow.updates` conclui a instalação na sessão do
usuário no Mac e repete tentativas pendentes a cada cinco minutos, mesmo
depois que o Linux sai da rede.

O agente verifica diariamente o Homebrew e também detecta mudanças na lista
de dependências. Ele instala fórmulas ausentes e atualiza as desatualizadas,
respeitando versões fixadas. A lista em `build-aux/macos/formulae.txt` contém
Python 3.14, PyGObject, GTK 4, Libadwaita, GStreamer, Adwaita Icon Theme e
librsvg. O Homebrew pode atualizar dependências necessárias dessas fórmulas.
Outros aplicativos que usam as mesmas bibliotecas também recebem as mudanças.

Uma mudança na versão, nos arquivos nativos, nos ícones do pacote ou nas
versões dessas bibliotecas faz o Mac recompilar o executável arm64. O agente
testa o código Python, a presença do reprodutor do GStreamer, a assinatura local e o
acesso ao Chaves antes da troca. Um auxiliar instalado separadamente preserva
sua identidade no Chaves entre compilações. As credenciais ficam fora dos
pacotes de atualização.

A troca do executável e a manutenção do Homebrew aguardam o fechamento do
PodFlow. A sessão aberta continua usando a versão com que iniciou. O Finder
mostra a versão do executável e **Sobre o PodFlow** mostra a versão do app.
Em `~/Library/Application Support/PodFlow`, os links `current` e `previous`
apontam para o código atual e o anterior. A pasta `PodFlow.previous` guarda
o executável anterior. As mudanças já feitas no Homebrew permanecem se um
teste posterior falhar. Atualizações do macOS e das ferramentas de linha de
comando da Apple ficam fora dessa manutenção.

No Mac, consulte o registro da manutenção e o estado do agente com os
comandos abaixo.

```bash
tail -n 30 ~/Library/Logs/PodFlow-updates.log
launchctl print "gui/$(id -u)/io.github.euvinicios.PodFlow.updates"
```

No Linux, consulte o histórico ou desative o envio de versões com os comandos
abaixo. A sincronização de dados e a manutenção local do Homebrew são independentes.

```bash
journalctl --user -u podflow-mac-update.service -n 20
systemctl --user disable --now podflow-mac-update.path podflow-mac-update.timer
```

Para reativar, execute `systemctl --user enable --now podflow-mac-update.path podflow-mac-update.timer`.

Os registros ficam em `~/Library/Logs/PodFlow.log` e
`~/Library/Logs/PodFlow-media.log`. Para remover só o agente de mídia, execute
no Mac.

```bash
launchctl bootout "gui/$(id -u)/io.github.euvinicios.PodFlow.media"
unlink ~/Library/LaunchAgents/io.github.euvinicios.PodFlow.media.plist
```
