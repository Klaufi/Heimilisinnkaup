# Þróunarstaða Heimilisinnkaupa

Þróunarafhending byggð á samþykktri hönnun frá 6. desember 2026 í [AGENTS.md](AGENTS.md).

| Áfangi | Staða |
| --- | --- |
| 0.0.1 | Upphaflegur Python-kjarni og 122 færslna þróunarverslunarskrá yfirfarin. Upphafleg 13 próf stóðust. |
| 0.1 | Stillingaflæði, Home Assistant líftími, atómísk og útgáfustýrð geymsla, aðgangsstýring, WebSocket og teljari prófuð í Home Assistant. |
| 0.2 | 122 færslna þróunarskrá, vikulegir tímar, Zone-flæði og tilkynningavél innleidd. Stofnun og endurnýting Zone prófuð í Home Assistant. Tilkynningar prófaðar með stýrðum viðtakendum. |
| 0.3 | Íslenskt og enskt Lovelace-kort, sjónrænn kortaritill og aðskilið stjórnunarspjald innleidd. |
| 0.4 | Innkaupalotur, samtímis breytingar, hópkaup og afturköllun innleidd og prófuð. |
| 0.5 | Kaupsaga, ábendingar, YAML gagnaflutningur og valfrjáls Local To-do flutningur innleidd og prófuð. |
| 1.0 | Útgáfusamþykki bíður gagna- og leyfisstaðfestingar og prófana sem krefjast raunverulegs kerfis. |

## Prófanir frá 6. desember 2026

- Python 3.14.10 og Home Assistant Core 2026.12.0 í einangruðu umhverfi. 66 pytest-próf og 29 undirpróf stóðust. Prófin ná meðal annars yfir nýtt stillingaflæði, uppfærslu gagnasniðs, endurræsingu, vistunarvillu, heimildir, raunverulega Zone-aðgerð hjá Home Assistant og flutning úr Local To-do.
- Chromium 156.0.8078.79 og Playwright 1.62.1. Tvær sjálfvirkar vafpaprófanir stóðust á síma-, spjaldtölvu- og skjáborðsbreidd. Þær prófa dagleg flæði, ljós og dökk þemu, kortaritil, íslenskt stjórnunarspjald, Zone-forskoðun, tilkynningaval og YAML-forskoðun með stýrðum WebSocket bakenda.
- Útgáfuathugun stöðvaðist samkvæmt hönnun vegna ósamþykktrar dreifingarskrár, óákveðins leyfis og ófrágenginna upplýsinga um GitHub-geymslu og viðhaldsaðila.

## Útgáfuforsendur

- Heimildir til endurdreifingar 17 hnita og annarra verslunargagna bíða staðfestingar. Varðveita þarf heimildatilvísun í HMS og rekjanleika samþykktra gagna.
- Staðfesta þarf GitHub eiganda, viðhaldsaðila og leyfi viðbótarinnar áður en dreifing hefst.
- Prófun á raunverulegum símum, staðsetningu í 40 m verslunarsvæðum, lifandi HACS uppsetningu og tengingu við einkamælaborð er háð síðari heimild. Einkaleg RAW skrá mælaborðs fylgdi ekki með.
- Gagnaprófun fyrir útgáfu er í `python scripts/check_release.py`. Hún stöðvar útgáfumeðferð á meðan forsendur vantar.

Einkastillingar voru lesnar til að staðfesta umfang og uppbyggingu. Þær eru geymdar í upphaflega vinnueintakinu undir `private_import/`.

## Samþættingarákvarðanir

- Lágmarksútgáfa í þróunarlýsingu HACS er Home Assistant 2026.12.0, sem samþættingarprófin keyrðu á. Eldri útgáfur eru óstaðfestar fyrir viðbótina í heild.
- Ný Zones eru stofnuð með stjórnendaaðgerð Home Assistant vefviðmótsins eftir staðfestingu. Forskoðunin birtir leið í innbyggðu Zone-stillingarnar þegar sú aðgerð er ótiltæk.
- Fjarlæging á uppsetningarfærslu lokar WebSocket áskriftum og fjarlægir kortaskráningu, stjórnunarspjald og teljara. Staðbundin gagnaskrá geymist fyrir endurvirkjun.
- Lágmarksstaðfesting fyrir áminningu er örugg viðvera í einni verslun. Ótiltæk staðsetning slítur dvöl en varðveitir vörn gegn tvöföldum tilkynningum í sömu heimsókn. Varanlegt merki er vistað áður en sending er reynd.
