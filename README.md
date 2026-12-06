# Heimilisinnkaup

Heimilisinnkaup er staðbundið innkaupakerfi fyrir Home Assistant með sameiginlegum innkaupalista, kaupsögu og staðsetningartilkynningum. Það vinnur með Home Assistant notendum og verslunarsvæðum. Kortið, stjórnunin og tilkynningarnar styðja íslensku og ensku.

**Þróunarútgáfa.** Sjá [þróunarstöðu](DEVELOPMENT.md) og [samþykkta hönnun](AGENTS.md).

## Viðmót

- **Innkaupalisti** sýnir ókeyptar vörur og virkar innkaupalotur. Þar er hægt að leiðrétta magn, bæta við tímabundinni vöru og staðfesta kaup eða afturköllun.
- **Allar vörur** sýnir föstu vöruskrána og gerir heimilismeðlimum kleift að biðja um vörur.
- **Kaupsaga** sýnir kaup, leyfilega afturköllun og áætlanir út frá fyrri kaupdagsetningum.
- **Stillingar** eru aðgengilegar Home Assistant stjórnendum úr kortinu. Þar er hægt að stjórna vörum, verslunum, heimilismeðlimum, tilkynningum og gagnaflutningi.

Viðbótarheitið í Home Assistant er **Heimilisinnkaup**. Stjórnandi getur klárað uppsetningu á **Heimilisinnkaup** í hliðarvalmyndinni og síðan valið samnefnt kort í kortavali mælaborðsins. Sjónræni kortaritillinn styður birtingarval. Stillingar eru vistaðar staðbundið og afhentar kortinu með staðfestu WebSocket sambandi. Teljarinn `sensor.heimilisvorur` gefur fjölda ókeyptra vörutegunda. Home Assistant velur laust auðkenni ef annað entity notar sama nafn.

Sjálfgefið þarf stjórnandi að velja heimilismeðlimi sem fá aðgang. Staðsetningartilkynningar byrja þegar stjórnandi hefur tengt virka verslun og einstakling við staðfest tilkynningatæki og virkjað boðin. Ótiltæk staðsetning stöðvar sjálfvirkar tilkynningar og slítur samfelldri dvöl. Innkaupalota heldur áfram sem óþekkt þar til áreiðanleg staðsetning liggur fyrir eða hámarkstíma er náð. Vörur eru skráðar keyptar með staðfestingu notanda.

## Staðbundin þróun

Keyrðu frá rót verkefnisins með Python 3.14.2 eða nýrra.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m pytest
```

Vafraprófin nota Node.js og Playwright með Chromium.

```sh
npm install --no-save --no-package-lock playwright@1.62.1
npx playwright install chromium
node --test tests/frontend.test.cjs
```

Prófunarumhverfið býr til einangraða Home Assistant stillingu. Meðfylgjandi `data_draft/` er staðbundin, óyfirfarin þróunarskrá. Heimild fyrir 105 hnitum er Staðfangaskrá Húsnæðis- og mannvirkjastofnunar (HMS). Prófunarskráin hefur einnig 17 hnit sem bíða yfirferðar. Dagleg virkni og handvirk verslunarskráning virka án hennar.

## English

Heimilisinnkaup is a local shopping integration for Home Assistant with a shared list, purchase history, store presence reminders and an Icelandic store catalog. Its Lovelace card offers Shopping list, All products and Purchase history views. Administrators manage the household through card settings. The compatibility sensor reports the number of pending product types. To run the private development checks, use Python 3.14.2 or newer and the commands above. See [development status](DEVELOPMENT.md) for release prerequisites.
