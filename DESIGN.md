# Direção visual

A referência é um **caderno de contas**: papel, tinta, linhas finas e números bem
tipografados. O app deve parecer feito por uma pessoa para os clientes dela, não
um painel genérico.

## O que evitamos (sinais de "site feito por IA")

Fontes padrão sem escolha (Inter, Roboto); gradientes roxo/índigo; texto com
gradiente; hero centralizado seguido de três cards com ícone; cards arredondados
com sombra em tudo; cards com borda lateral colorida; glassmorphism; emojis como
ícones; rótulos em CAIXA ALTA espaçada acima de cada título; frases como
"desbloqueie seu potencial financeiro"; pílulas em todos os botões; animações de
entrada em tudo.

## Tokens

| Token        | Claro     | Escuro    | Uso                                              |
|--------------|-----------|-----------|--------------------------------------------------|
| `--papel`    | `#F2EDE3` | `#151B18` | fundo                                            |
| `--papel-2`  | `#E8E1D3` | `#1E2622` | áreas rebaixadas, trilho das barras              |
| `--tinta`    | `#1E2B25` | `#EDE6D8` | texto, botão principal, saídas                   |
| `--tinta-2`  | `#4A5450` | `#B9B2A4` | texto secundário                                 |
| `--apagado`  | `#6F6A60` | `#8E887B` | legendas, eixos                                  |
| `--linha`    | `#D6CDBB` | `#2E3832` | filetes                                          |
| `--mata`     | `#2F5D46` | `#7FB394` | entradas, valores positivos                      |
| `--brasa`    | `#B5462E` | `#E08A6E` | saídas nos gráficos, alertas                     |
| `--mostarda` | `#C9962B` | `#D9AE52` | marca do item ativo, foco                        |

Saídas ficam na cor da tinta nas listas (não pintamos todo gasto de vermelho);
entradas ficam em verde com sinal de `+`.

## Tipografia

- **Newsreader** (serifada editorial): títulos e números grandes, com
  `font-variant-numeric: lining-nums tabular-nums`.
- **Public Sans** (sem serifa neutra, boa leitura em tela pequena): texto, rótulos,
  formulários. A Atkinson Hyperlegible foi testada e descartada porque o zero
  cortado ("2Ø26") parecia erro em datas.
- Fontes hospedadas no próprio servidor (sem Google Fonts: evita mandar o IP do
  cliente para terceiros).
- Corpo de 17px; campos com pelo menos 16px para o iPhone não dar zoom.

## Layout

- Mobile primeiro, uma coluna, margem de 18px.
- Navegação por abas no rodapé no celular (respeita a área segura do iPhone);
  vira menu no topo a partir de 900px.
- Listas separadas por filetes em vez de cards. Raio de 6px em botões e campos.
- Sem sombras e sem gradientes.

## Texto

Português direto, segunda pessoa ("você"), sem ponto de exclamação e sem jargão de
marketing. Mensagens de erro dizem o que aconteceu e o que fazer.
