"""Apple Podcasts genre tree with Brazilian Portuguese names.

Generated from https://itunes.apple.com/WebObjects/MZStoreServices.woa/ws/genres?id=26&cc=br
Note: the legacy IDs 1311 (News) and 1315 (Science) are ignored by Apple's
charts; the current ones are 1489 and 1533.
"""

from __future__ import annotations

import unicodedata

from ..i18n import N_, _, current_language

TOP_GENRES: dict[int, str] = {
    1301: N_("Artes"),
    1303: N_("Comédia"),
    1304: N_("Educação"),
    1305: N_("Crianças e família"),
    1309: N_("Filme e TV"),
    1310: N_("Música"),
    1314: N_("Religião e espiritualidade"),
    1318: N_("Tecnologia"),
    1321: N_("Negócios"),
    1324: N_("Sociedade e cultura"),
    1483: N_("Ficção"),
    1487: N_("História"),
    1488: N_("True Crime"),  # Apple BR: "Crimes verídicos"
    1489: N_("Notícias"),
    1502: N_("Lazer"),
    1511: N_("Governo"),
    1512: N_("Saúde e fitness"),
    1533: N_("Ciência"),
    1545: N_("Esportes"),
}

SUBGENRES: dict[int, tuple[str, int]] = {
    1306: (N_("Culinária"), 1301),
    1402: (N_("Design"), 1301),
    1405: (N_("Artes cênicas"), 1301),
    1406: (N_("Artes visuais"), 1301),
    1459: (N_("Moda e beleza"), 1301),
    1482: (N_("Livros"), 1301),
    1495: (N_("Improvisação"), 1303),
    1496: (N_("Entrevistas cômicas"), 1303),
    1497: (N_("Stand-up"), 1303),
    1498: (N_("Aprenda um idioma"), 1304),
    1499: (N_("Como fazer"), 1304),
    1500: (N_("Autoajuda"), 1304),
    1501: (N_("Cursos"), 1304),
    1519: (N_("Educação para crianças"), 1305),
    1520: (N_("Histórias para crianças"), 1305),
    1521: (N_("Parentalidade"), 1305),
    1522: (N_("Animais"), 1305),
    1561: (N_("Avaliações de TV"), 1309),
    1562: (N_("Nos bastidores"), 1309),
    1563: (N_("Avaliações de filmes"), 1309),
    1564: (N_("Filmes históricos"), 1309),
    1565: (N_("Entrevistas de filmes"), 1309),
    1523: (N_("Comentários sobre música"), 1310),
    1524: (N_("História da música"), 1310),
    1525: (N_("Entrevistas de música"), 1310),
    1438: (N_("Budismo"), 1314),
    1439: (N_("Cristianismo"), 1314),
    1440: (N_("Islã"), 1314),
    1441: (N_("Judaísmo"), 1314),
    1444: (N_("Espiritualidade"), 1314),
    1463: (N_("Hinduísmo"), 1314),
    1532: (N_("Religião"), 1314),
    1410: (N_("Carreiras"), 1321),
    1412: (N_("Investimentos"), 1321),
    1491: (N_("Administração"), 1321),
    1492: (N_("Marketing"), 1321),
    1493: (N_("Empreendedorismo"), 1321),
    1494: (N_("Sem fins lucrativos"), 1321),
    1302: (N_("Diários"), 1324),
    1320: (N_("Viagens e lugares"), 1324),
    1443: (N_("Filosofia"), 1324),
    1543: (N_("Documentário"), 1324),
    1544: (N_("Relacionamentos"), 1324),
    1484: (N_("Drama"), 1483),
    1485: (N_("Ficção científica"), 1483),
    1486: (N_("Ficção cômica"), 1483),
    1490: (N_("Notícias de negócios"), 1489),
    1526: (N_("Notícias diárias"), 1489),
    1527: (N_("Política"), 1489),
    1528: (N_("Notícias de tecnologia"), 1489),
    1529: (N_("Notícias esportivas"), 1489),
    1530: (N_("Comentários de notícias"), 1489),
    1531: (N_("Notícias de entretenimento"), 1489),
    1503: (N_("Automotivo"), 1502),
    1504: (N_("Aviação"), 1502),
    1505: (N_("Hobbies"), 1502),
    1506: (N_("Artesanato"), 1502),
    1507: (N_("Jogos"), 1502),
    1508: (N_("Casa e jardim"), 1502),
    1509: (N_("Videogames"), 1502),
    1510: (N_("Animação e mangá"), 1502),
    1513: (N_("Saúde alternativa"), 1512),
    1514: (N_("Boa forma"), 1512),
    1515: (N_("Nutrição"), 1512),
    1516: (N_("Sexualidade"), 1512),
    1517: (N_("Saúde mental"), 1512),
    1518: (N_("Medicina"), 1512),
    1534: (N_("Ciências naturais"), 1533),
    1535: (N_("Ciências sociais"), 1533),
    1536: (N_("Matemática"), 1533),
    1537: (N_("Natureza"), 1533),
    1538: (N_("Astronomia"), 1533),
    1539: (N_("Química"), 1533),
    1540: (N_("Ciências da terra"), 1533),
    1541: (N_("Ciências da vida"), 1533),
    1542: (N_("Física"), 1533),
    1546: (N_("Futebol"), 1545),
    1547: (N_("Futebol americano"), 1545),
    1548: (N_("Basquete"), 1545),
    1549: (N_("Beisebol"), 1545),
    1550: (N_("Hóquei"), 1545),
    1551: (N_("Corrida"), 1545),
    1552: (N_("Rugby"), 1545),
    1553: (N_("Golfe"), 1545),
    1554: (N_("Críquete"), 1545),
    1555: (N_("Luta livre"), 1545),
    1556: (N_("Tênis"), 1545),
    1557: (N_("Voleibol"), 1545),
    1558: (N_("Natação"), 1545),
    1559: (N_("Mundo selvagem"), 1545),
    1560: (N_("Esportes de fantasia"), 1545),
}

# Curated shelves for Explore, in display order (spec IDs, corrected).
FEATURED_GENRES: list[int] = [1489, 1303, 1318, 1324, 1321, 1488, 1533, 1304]

# Categories offered by the Rankings filter.
CHART_GENRES: list[int] = FEATURED_GENRES + [1545, 1512, 1487, 1483, 1309, 1310,
                                             1301, 1305, 1502, 1314]

PODCASTS_ROOT_GENRE = 26


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").casefold().strip()
    return "".join(c for c in text if not unicodedata.combining(c))


_NAME_TO_TOP: dict[str, int] = {}
for _gid, _name in TOP_GENRES.items():
    _NAME_TO_TOP[_fold(_name)] = _gid
for _gid, (_name, _parent) in SUBGENRES.items():
    _NAME_TO_TOP[_fold(_name)] = _parent
_NAME_TO_TOP[_fold(N_("Crimes verídicos"))] = 1488
_NAME_TO_TOP[_fold("Podcasts")] = PODCASTS_ROOT_GENRE


def top_level(genre_id: int | None) -> int | None:
    """Map a (sub)genre ID to its top-level genre ID."""
    if genre_id is None:
        return None
    genre_id = int(genre_id)
    if genre_id in TOP_GENRES:
        return genre_id
    if genre_id in SUBGENRES:
        return SUBGENRES[genre_id][1]
    return None


def top_level_for_name(name: str | None) -> int | None:
    if not name:
        return None
    return _NAME_TO_TOP.get(_fold(name))


def genre_name(genre_id: int | None) -> str:
    if genre_id is None:
        return ""
    genre_id = int(genre_id)
    if genre_id in TOP_GENRES:
        return TOP_GENRES[genre_id]
    if genre_id in SUBGENRES:
        return SUBGENRES[genre_id][0]
    return ""


def display_genre(genre_id: int | None, source_name: str) -> str:
    """Localize a catalog genre without changing the stored category."""
    if current_language() == "pt_BR":
        return source_name
    if source_name and _(source_name) != source_name:
        return _(source_name)
    return _(genre_name(genre_id)) or source_name
