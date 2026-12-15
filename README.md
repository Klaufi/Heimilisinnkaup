# Heimilisinnkaup

Sameiginlegur innkaupalisti fyrir Home Assistant. Bættu vörum á listann, merktu þær keyptar og sjáðu kaupsögu. Haltu inni á fastri vöru til að sjá síðustu kaup og áætlaðan næsta kaupdag.

Viðbótin styður íslensku og ensku, staðsetningartilkynningar og útlit innblásið af Bubble Card og Mushroom.

## Uppsetning

Þú þarft **Home Assistant 2026.12.0 eða nýrra**.

1. Sæktu **Source code (zip)** á [útgáfusíðunni](https://github.com/Klaufi/Heimilisinnkaup/releases).
2. Afþjappaðu skránni og afritaðu möppuna `custom_components/heimilisinnkaup` úr pakkanum í stillingamöppu Home Assistant.
3. Endurræstu Home Assistant og veldu **Heimilisinnkaup** undir **Settings → Devices & services → Add integration**.
4. Opnaðu **Heimilisinnkaup** í hliðarvalmyndinni til að ljúka stillingum. Bættu síðan **Heimilisinnkaup**-kortinu við mælaborðið með kortaritlinum.


## Verslanaskrá fyrir sjálfvirkni (valfrjálst)

Virkja má **Birta verslanaskrá fyrir sjálfvirkni** í Heimilisinnkaup → Tilkynningar
og innkaup → Samþætting við sjálfvirkni, eða Settings → Devices & services →
Heimilisinnkaup → Configure. Vistaðu stillinguna. Sjálfgefið er slökkt;
skynjarinn er þá ótiltækur og birtir engin verslunargögn. Breytingar virka
án endurræsingar. Ef skynjarinn var handvirkt gerður óvirkur í entity registry
þarf einnig að virkja hann þar. Sjálfgefið entity ID er `sensor.heimilisinnkaup_verslanir`;
notaðu raunverulegt entity ID ef því hefur verið breytt.

Staða er fjöldi virkra, óafskráðra verslana með tengt Zone. Attribute
`schema_version` er `1` og `stores` er listi með `id`, `name`, `zone`,
`enabled`, `hours` (mon–sun, listi af [frá, til] tímabilum) og `is_open`.
Zone entity er heimild hnitanna og radíuss; notendur sjálfvirkni þurfa að
staðfesta að Zone sé tiltækt. Engin persónu-, vöru- eða kaupsögugögn fylgja.
Athugið að virk skynjara-attributes eru aðgengileg HA notendum sem hafa
lesheimild á entity, ekki aðeins stjórnendum. Verslanalisti er undanskilinn Recorder.

```jinja
{% set stores = state_attr('sensor.heimilisinnkaup_verslanir', 'stores') or [] %}
{{ stores | selectattr('is_open', 'eq', true) | map(attribute='name') | list }}
```

Skynjarinn endurmetur opnun við hver mínútumót og þegar vistuð verslunargögn
breytast. Opnun er samkvæmt vikulegri skrá og staðartíma HA, **ekki staðfest
raunopnun**. Engin hátíðaropnun, dagsetningarundantekning eða sjálfvirk
vefuppfærsla er studd. Notandi sér um að gera verslun óvirka eða breyta
vikutöflu vegna frídaga og endurvirkja að lokinni lokun.
Óvirkar verslanir detta úr listanum. Sjálfvirkni skal meðhöndla ótiltækan
skynjara eða Zone sem óþekkta stöðu, ekki opna verslun.
