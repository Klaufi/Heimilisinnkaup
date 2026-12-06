# Heimilisinnkaup — verkefnislýsing fyrir Codex

**Staða:** 6. desember 2026. Samþykkt vörulýsing og þróunarafhending, ekki uppsetningarhæf útgáfa.

## 0. Verkefni Codex og forgangur heimilda

Þróaðu sjálfstæða, opinbera Home Assistant Custom Integration, `heimilisinnkaup`, með eigin dashboard-korti `custom:heimilisinnkaup-card`, til dreifingar í HACS. Markmiðið er fullbúið og prófað staðbundið innkaupakerfi. Verkefnið var áður Innkaup V2 í YAML; sú þróunarleið er lögð til hliðar. Notandinn hefur ekki sett V2 eða nýju viðbótina upp og vill ekki setja upp hverja milliversjón.

Þessi skrá er nýjasta samþykkta hönnunin og gengur framar eldri README, kóða, YAML, forsýningum og athugasemdum. Sérstaklega: **engin hátíðaropnun eða dagsetningarundantekningar; sjálfgefinn Zone-radíus 40 m; innbyggð íslensk verslunarskrá auk handvirkrar skráningar; sjálfvirkt og handvirkt val tilkynningatækja.**

- Byrjaðu á að skoða raunverulegar skrár og keyra próf. Endurnýttu það sem virkar; ekki gera ráð fyrir að óinnleidd virkni sé þegar til.
- Þróaðu í afmörkuðum áföngum með prófum. Skilaðu virkum kóða, ekki eingöngu útlitsforsýningum. Haltu stöðu, takmörkunum og prófunarniðurstöðum skráðum.
- Staðfestu núgildandi HA og HACS API, sérstaklega Zone-stofnun, tilkynningar og skráningu frontend resource. Ekki byggja á óstaðfestum eða einkareknum API ef stöðug opinber leið er til. Tilgreindu lágmarksstudda HA útgáfu eftir prófun.
- Ekki birta GitHub repository, gefa út release, setja upp í raunverulegu Home Assistant eða breyta núverandi kerfi án sérstakrar heimildar. Ekki kalla viðbótina tilbúna fyrr en samþykktarskilyrðin standast.
- Engin einkagögn, heimilisauðkenni eða óheimil kortagögn mega fara í opinbera útgáfu. Sjá kafla 11 og `.gitignore`.

## 1. Markmið, umfang og grunnhönnun

| Atriði | Samþykkt ákvörðun |
|---|---|
| Heiti / domain | Heimilisinnkaup / `heimilisinnkaup` |
| Dreifing | GitHub repository `heimilisinnkaup`, HACS integration, GitHub Releases |
| Tegund | Custom Integration, ekki Supervisor Add-on |
| Bakendi / frontend | Python / JavaScript, sérhannað Lovelace-kort |
| Tungumál | Íslenska og enska í öllu viðmóti, villum, stillingum og tilkynningum |
| Markhópur | Fyrst og fremst Íslendingar; handvirk skráning virkar líka utan Íslands |
| Geymsla | Staðbundin, engin áskrift, engin skýjageymsla eða nauðsynleg utanaðkomandi API |
| UI | Bubble Card-innblásinn stíll, HA theme variables, mobile-first og einnig spjaldtölvur/skjáborð |
| Háðir íhlutir | Engin krafa um Bubble Card eða Auto Entities; enginn helper fyrir hverja vöru |
| Stillingar | Allt nauðsynlegt í UI; valfrjáls YAML inn-/útflutningur |

Aðgreina daglegt sameiginlegt innkaupaviðmót og stjórnunarviðmót. Stjórnendur breyta grunnstillingum; heimilismeðlimir geta sinnt daglegum innkaupum. Opinber uppsetning inniheldur ekki persónulegar verslanavalstillingar, heimilis-Zones, síma eða persónuauðkenni. **Hún inniheldur almenna íslenska verslunarskrá sem notendur velja úr**, en stofnar ekki sjálfkrafa öll Zones landsins.

## 2. Fyrsta uppsetning og stjórnunarviðmót

Uppsetningarflæði: HACS → Settings / Devices & services / Add integration → tungumál (íslenska/enska eða HA tungumál) → stofna vöruflokka/vörur eða velja almenna byrjunarskrá → velja verslanir úr íslensku skránni eða stofna handvirkt → velja heimilismeðlimi og tilkynningatæki → bæta dashboard-korti við. Hægt að sleppa valfrjálsum skrefum og klára seinna; tilkynningar óvirkar þar til staðfestir viðtakendur og virkar verslanir eru til.

Stjórnunarvalmynd:
- Vörur og flokkar: stofna, breyta, færa milli flokka, endurnefna, eyða/afvirkja. Saga má ekki tapast við endurnefningu. Stöðug auðkenni. Stjórnun tákna, sjálfgefins magns, eininga og kjörverslana.
- Verslanir: innflutningur úr íslenskri skrá, handvirk skráning, tenging við Zones, vikulegir tímar, radíus, virkt/óvirkt, forsýning, breyta/eyða tengingu. Ekki eyða Zone sem notandinn á sjálfur með því að fjarlægja verslun.
- Heimilismeðlimir: HA User og `person.*` tenging, sjálfvirk leit að tækjum og handvirkt val tilkynningaviðtakenda.
- Tilkynningar: virkja/slökkva, viðverutími, bil milli boða, opnunartímar, prufutilkynning, dashboard slóð.
- Innkaupastilling: sjálfvirk lokun, hámarkstími.
- Kaupsaga: lengd sögu, ábendingar, afturköllunartími.
- Útlit og tungumál: litir, birtingarval, HA theme og tungumál.
- Gagnaflutningur: inn- og útflutningur vöruskrár og stillinga (YAML), afrit og innflutningur/endurheimt kaupsögu; forsýning og staðfesting áður en gögnum er breytt.

Notandinn þarf ekki að skrifa YAML eða endurræsa HA þegar hann breytir venjulegum stillingum. Nota innbyggða HA selectors og viðmót þar sem við á. Heimila breytingar aðeins frá staðfestum stjórnanda í bakenda, ekki bara fela tannhjól í UI.

## 3. Vörur, innkaupalisti og aðgerðir

### Fastar vörur

Fastar heimilisvörur eru áfram sýnilegar í „Allar vörur“ þótt ekki sé beðið um þær. Hver vara hefur stöðugt ID (óháð nafni), nafn, flokk, tákn (MDI), sjálfgefið magn (1), valfrjálsa mælieiningu (stk., pakkar o.fl.) og 0–n kjörverslanir. Flokkar hafa eigin nafn, ID og tákn. Almenn byrjunarskrá er valfrjáls; notandi getur byrjað með tóma skrá. Dæmi úr upphaflegri skrá:

| Flokkur | Vörur |
|---|---|
| Baðherbergi | Klósettpappír, Handsápa, Klósetthreinsir, Tannkrem, Sjampó, Sturtusápa |
| Eldhús | Eldhúspappír, Uppþvottavélatöflur, Uppþvottalögur, Ruslapokar, Álpappír, Bökunarpappír |
| Þvottahús | Þvottaefni, Blettaeyðir |
| Hreinlætisvörur | Alhliða hreinsir, Glerhreinsir |

### Sameiginlegur listi

- „Vantar“ stofnar eina virka beiðni fyrir vöru. Skrá hver bað um hana og hvenær (staðfest innskráð HA User ID og tími). Ekki taka nafn kaupanda/beiðanda óstaðfest úr frontend eða álykta út frá GPS.
- Sýna beiðanda, dag/tíma, magn og athugasemdir. Hægt að breyta magni með +/− og texta í UI. Kjörverslun má velja fyrir vöru/beiðni, eina eða fleiri, eða allar ef engin valin.
- „Hætta við beiðni“ fjarlægir hana af virkum lista án þess að skrá kaup eða breyta fyrri sögu.
- „Keypt“ er meðvituð aðgerð. Skrá kaupanda, nákvæman tíma, magn, verslun ef þekkt og beiðnisupplýsingar. Varan hverfur af virkum lista en helst í fastri skrá. Óþekkt verslun er óskráð; ekki búa til gögn.
- „Kaupa allt“ með skýrri staðfestingu og samstilltri batch-aðgerð; vernda nýjar beiðnir sem bættust við eftir að glugginn var opnaður. Afturköllun þarf að virka fyrir batch-kaup líka (fyrirhuguð UI-virkni, ekki í kjarnanum enn).
- Tímabundin vara (t.d. mjólk) stofnuð beint úr daglegu viðmóti með nafni, magni, athugasemd og kjörverslun. Hún er ekki föst vara; felst af virkum lista eftir kaup/hætt við en geymist eftir þörfum fyrir afturköllun og sögu. Ekki þurfa YAML.
- Allir sjá nýjustu stöðu í rauntíma. Samtímis breytingar eða tvöfaldur smellur mega ekki tvískrá kaup eða yfirskrifa nýrri beiðni. Nota revision/optimistic concurrency og backend lock. Birta skýr skilaboð um úrelt ástand, sækja nýjustu gögn.

### Kjörverslun

Kjörverslanir eru **ábendingar**, ekki takmarkanir. Vörur sem passa við verslunina sem notandi er í raðast efst; aðrar sjást líka. Tilkynning gefur fjölda vara sem henta og fjölda annarra vara. Notandi má kaupa hvað sem er í hvaða verslun sem er. Vörur án kjörverslunar henta öllum verslunum. Forgangsstilling á borð við high/normal hefur ekki verið samþykkt og er ekki hluti af fyrstu útgáfu.

### Afturköllun

Afturkalla kaup innan 24 klst. frá kaupi. Endurheimta nákvæma fyrri beiðni (beiðanda, tíma, magn, athugasemdir, kjörverslanir), fyrri kaupsögu og tímabundna vöru. Fjarlægja röngu kaupfærsluna, ekki falsa ný kaup. Aðgerðin má aldrei yfirskrifa nýrri beiðni eða óskyldar breytingar. Hafna úreltri afturköllun með skýrum skilaboðum. Bjóða flýtiafturköllun strax eftir kaup og aðgengilega leið úr sögu innan tímamarka.

## 4. Daglegt dashboard-kort

Eigið responsive kort, `custom:heimilisinnkaup-card`. Einn samræmdur stíll, dökkt og ljóst HA þema, íslensk/ensk þýðing, aðgengileg snertisvæði. Nota HA þemabreytur og MDI tákn; ekki afrita sérhæfðan Bubble Card kóða. Þrír flipar:

**Innkaupalisti / Vantar (Shopping list):** fjöldi ókeyptra vörutegunda, samantekt keyptra vara (tímabil skal vera skýrt), staða virkra innkaupa, vörur flokkaðar. Vörukort með tákni, heiti, magni, „Vantar · [beiðandi]“, beiðnitíma, valfrjálsri athugasemd og kjörverslun. „✓ Keypt“, þrír punktar fyrir breytingar, „Hætta við beiðni“. Innsláttur fyrir tímabundna vöru; „Kaupa allt“ með staðfestingu. Tómur listi sýnir skýr skilaboð.

**Allar vörur (All products):** fastar vörur flokkaðar, „Vantar“ eða ekki á lista, „+ Vantar“ aðgerð, sömu breytingarmöguleikar. Ekki gefa í skyn að raunverulegar birgðir hafi verið mældar: „Til“ í fyrri forsýningu þýddi aðeins að vara væri ekki á lista.

**Kaupsaga (Purchase history):** nýleg kaup (vara, magn, kaupendur, tími, verslun), afturköllun ef heimil, síðasti kaupdagur, meðaltími milli kaupa og snjallar ábendingar. Framvindustika og texti „Athuga birgðir“ ef við á; ekki villa á sér heimildir um raunverulega notkun.

Haus: Heimilisinnkaup, fjöldateljarar, hefja/ljúka innkaupum; stjórnunarstillingar aðgengilegar admin (tannhjól eða Configure). Appið má ekki reiða sig á liti einvörðungu: texti og tákn með. Grænt fyrir keypt/ekki á lista, appelsínugult fyrir vantar/athuga birgðir, blátt fyrir virk innkaup; litir aðlagast þema. Gagnvirk sýnidæmi í spjallinu voru aðeins frumgerðir, ekki tilbúinn frontend.

Dæmi um fyrirhugaða kortastillingu (API samræma við endanlega útfærslu):

```yaml
type: custom:heimilisinnkaup-card
entity: sensor.heimilisvorur
show_history: true
show_categories: true
show_shopping_status: true
allow_custom_items: true
theme: bubble
```

Dagleg notkun á að vera möguleg án YAML með visual card editor. Skráningu frontend resource og útgáfu JS bundle þarf að prófa; ekki gera ráð fyrir að HACS integration flokkur sjái sjálfkrafa um kortið.

## 5. Kaupsaga og snjallar ábendingar

- Geyma síðustu 30 kaup hverrar fastrar vöru sjálfgefið, með stillanlegri lengd. Saga á að lifa endurræsingu, uppfærslu og endurnefningu. Tímabundin vara getur átt kaupfærslu; ekki reikna venjulega endurkaupaáætlun á henni.
- Kaupfærsla: stöðugt ID, product ID, tíma, kaupanda, magn, verslun eða óþekkt, afrit af beiðni. Eldri innfluttir kaupdagar án upplýsinga um magn/kaupendur eru merktir óþekktir.
- Eftir minnst 4 kaup á ólíkum dögum, reikna meðaltal daga milli kaupa og daga frá síðasta kaupi. Nota staðardagsetningu HA; mörg kaup sama dag mynda ekki gervi núll daga bil. Við 85% af meðaltali birtist „Athuga birgðir“ ef varan er ekki þegar á lista. Valfrjálst að slökkva á ábendingum og stilla mörkin.
- Aldrei bæta vörum sjálfkrafa á lista eða fullyrða að þær séu uppurnar. Þetta eru áætlanir, ekki birgðamælingar.
- Afturköllun skilar fyrri sögu, einnig færslu sem kann að hafa dottið út vegna 30 færslna takmarks.

## 6. Innkaupastilling (shopping session)

Hver heimilismeðlimur getur hafið/lokið innkaupum handvirkt, úr kortinu eða aðgerð á tilkynningu. Sýna nafn, verslun ef þekkt, upphafstíma og liðinn tíma. Hægt að velja verslun handvirkt ef staðsetning óljós. Fleiri en einn geta verið að versla samtímis; sýna alla virka. Markmið að draga úr tvíkaupum, ekki læsa sameiginlega listanum.

Sjálfvirk lokun eftir 5 mínútna samfellda brottför frá verslun, eða 120 mínútna hámarkslengd. Ef staðsetning er óþekkt á ekki að álykta um kaup; útfærðu skýra reglu um ótiltæka staðsetningu og hámarkstíma. GPS-flökt má ekki loka session óþarflega. **Aldrei merkja vörur keyptar sjálfkrafa við brottför eða lokun session.** Engin sjálfgefin „innkaupum lokið“ tilkynning til allra (hugmynd sem var ekki valin).

## 7. Verslanir, Zones og opnunartímar

### 7.1 Handvirk skráning — virkar hvar sem er

Stillingargluggi: Nafn verslunar → Zone (`zone.*` listi sóttur úr HA) → opnunartími frá/til fyrir hvern vikudag → verslun virk/óvirk. Heimilisfang og radíus ef við á. Möguleiki á að velja fyrirliggjandi Zone eða stofna nýtt með hnitum og staðfestingu. Breyta/eyða verslun og tengingu í UI án breytingar á öðrum Zones.

Vikutafla með sjö línum, mán.–sun., „Opið“, „Frá“, „Til“. Lokaður dagur er skráður lokaður; sólarhringsopnun er 00:00–24:00. Afrita mánudag yfir alla vikuna og flýtival „Opið allan sólarhringinn“. Engin sérstök hátíðaropnun, engar dagsetningarundantekningar, engin sjálfvirk skönnun eða uppfærsla frá verslunarvefjum. Á frídegi gildir venjuleg vika nema notandi geri verslun óvirka.

Opnunartími er staðartími Home Assistant. Opnun meðtalin, lokun undanskilin. Leyfa 24:00 aðeins sem endatíma. Tíma yfir miðnætti þarf að túlka rétt (t.d. 08–00 sem 08–24); halda UI einföldu, normalize-a tímabil og prófa umskipti vikudaga. Ógildur tími má ekki virkja tilkynningu. Venjulegt 07:30–23:59 skal varðveita eins og heimild segir, ekki breyta ómerkt í 24/7. Mjódd og Aðaltorg eru sannanleg 24/7 og geymd sem 00–24.

### 7.2 Íslenska verslunarskráin — lykileiginleiki opinberu viðbótarinnar

Innbyggður, staðbundinn listi yfir verslanir á Íslandi. Notandi velur sveitarfélag/svæði og síðan þær verslanir sem hann vill nota. **Höfuðborgarsvæðið saman í einum flokki**, en varðveita rétt sveitarfélag í gögnum. Önnur svæði flokkuð eftir sveitarfélögum (ekki aðeins póstbæjum). Hægt að bæta fleiri sveitarfélögum og verslunum við síðar. Ekki nota áætlaða staðsetningu notanda eða senda einkastaðsetningu til vefsíðu; val er handvirkt.

Forsýningarflæði:

1. „Bæta við íslenskum verslunum“ → velja sveitarfélag/svæði (t.d. Akureyri eða Höfuðborgarsvæðið).
2. Sýna verslanir í svæðinu, eftir keðju og/eða stafrófi. Birta nafn, heimilisfang, vikulegan opnunartíma og stöðu Zone: til / vantar / óljós samsvörun. Velja einstakar verslanir eða allar sýnilegar.
3. Forskoða hnit á korti og radíus (40 m sjálfgefið). Sýna mögulega skörun og mögulegar eldri Zones, bjóða upp á að velja rétt Zone eða breyta hnitum/radíus.
4. Við staðfestingu, endurnýta fyrirliggjandi Zones og stofna eingöngu þau sem vantar. Nýtt Zone með heiti verslunar, WGS84 lat/lon, radíus 40 m og `mdi:cart`. Stöðugt og læsilegt Zone ID, en nota raunverulegt entity ID sem HA skilar. Ekki yfirskrifa eða endurnefna eldri Zones sjálfkrafa.
5. Vista verslun og Zone-tengingu, afrita vikulega opnunartíma úr skránni sem notandi getur breytt. Birta niðurstöðu fyrir hverja verslun (stofnað/endurnýtt/þarf yfirferð/villa). Endurtekin keyrsla má ekki tvítaka.

**Zone matching:** athuga áður vistað store ID → zone ID, nákvæm auðkenni/nöfn, staðsetningu og þekkt alias; nálægð ein og sér er ekki fullnægjandi fyrir tvær verslanir á sama svæði. Ef óljóst, biðja notanda um val. Ekki gera ráð fyrir að innbyggt store ID sé það sama og Zone ID notandans. Notandinn gæti þegar haft breyttan radíus. Aldrei breyta því sjálfkrafa. Halda utan um eignarhald/tengingar svo fjarlæging verslunar eyði ekki óvart Zone sem önnur automation notar. Staðfestu hvaða Zone-stofnun API HA útgáfan styður; ef örugg forritunarleið er ekki tiltæk, gera handvirkt staðfestingarflæði frekar en að skrifa beint í `.storage`.

**Skörun:** 40 m er samþykkt sjálfgefið gildi til að prófa í fyrstu útgáfu. Sýna viðvörun ef radíusar skarast og leyfa breytingu per verslun. Gera ekki sjálfkrafa tilraun til að leiðrétta öll svæði; laga síðar eftir raunverulegri reynslu. Ef fleiri en ein verslun passar við staðsetningu, ekki senda mörg boð eða gefa ranga verslun sem vissa; leyfa notanda að velja. GPS-nákvæmni og húsnæðisstærð geta valdið því að 40 m nær ekki yfir allan staðinn.

### 7.3 Raunveruleg gagnaskrá fylgir með

`data_draft/heimilisinnkaup_verslunarskra_hnit_40m.json` er nýjasta nákvæma gagnaskráin (ekki eldri 75 m eða ófullkomin útgáfa). Allar 122 færslur með einstöku ID, heiti, keðju, heimilisfangi, sveitarfélagi/svæði, vikulegum tímum, lat/lon, 40 m og heimildaupplýsingum. `weekly_hours` notar `mon` ... `sun` og `{"from":"09:00","to":"20:00"}`. Eldri Python-kjarni notar annað format (`hours` með lista af tímabilum), þannig að þörf er á samræmdu validation og umbreytingu. Staðfestu schema; ekki endurskrifa allt safnið frá minni eða giska á hnit.

| Keðja | Verslanir | Opinber heimild |
|---|---:|---|
| Bónus | 33 | https://bonus.is/finna-verslun/ |
| Krónan | 27 | https://kronan.is/verslanir |
| Nettó | 21 | https://www.netto.is/verslanir-og-opnunartimar |
| Kjörbúðin | 16 | https://kjorbudin.is/verslanir/ |
| Krambúðin | 11 | https://www.krambudin.is/opnunartimar/ |
| Hagkaup | 7 | https://www.hagkaup.is/opnunartimar |
| Spar | 6 | https://sparisland.is/verslanir/ |
| Costco | 1 | https://www.costco.is/contact |
| **Samtals** | **122** | Gögn skráð 2026-12-06 |

Höfuðborgarsvæðið: 62 færslur; Akureyri: 9; alls 30 svæðaflokkar (staðfest með talningu í JSON). Nettó-tímar voru handstaðfestir af notanda fyrir alla sjö vikudagana; ekki sækja þá aftur nema ný yfirferð sé beðin. Mjódd og Aðaltorg 24/7; Glerártorg 09–20, Hrísalundur 09–21. Bónus Langholt 09–20 alla daga staðfest af notanda.

Hnit: 105 úr Staðfangaskrá HMS (þar af fjórar yfirfarnar samsvaranir); 17 gefin upp af notanda með óstaðfesta frumheimild/endurdreifingarheimild. Staðfangaskrá: https://hms.is/gogn-og-maelabord/grunngogntilnidurhals/stadfangaskra ; WGS84/EPSG:4326; upprunaleg CSV 139.891 færslur. Nákvæm heimild og SHA-256 varðveitt í JSON. Tilgreina HMS sem heimild. Hnit eru ekki öll staðfest inngangshnit.

Endurreiknað á 7.381 pörum (122 choose 2): við 40 m eru tvö skörunarpör: Bónus Kringlan og Hagkaup Kringlan (0 m, sömu hnit verslunarmiðstöðvar); Bónus Miðstræti og Krónan Vestmannaeyjar (61,8 m). Önnur pör skarast ekki samkvæmt hnitum skrárinnar og 40 m radíus. Hafa í huga að notendur geta verið með stærri fyrirliggjandi Zones.

**Mikilvægt fyrir útgáfu:** staðbundin prófunarskrá er full með 122 hnitum en 17 hnit mega ekki fara í opinbera dreifingu fyrr en frumheimild og heimild til endurdreifingar hefur verið staðfest, eða þau endurnýjuð með löglegum, opinberum heimildum. Ekki nota Google Maps sem varanlegan hnitagagnagrunn án viðeigandi réttinda. Yfirfara einnig endurdreifingu annarra verslunargagna, heimilisföng og sveitarfélagsflokkun; varðveita heimildir, ekki lofa sjálfvirkri uppfærslu. `data_draft/` er undanskilið git viljandi. Framleiðslugögn verða til eftir þessa yfirferð, ekki bara með því að fjarlægja viðvörunarmerkingar. HMS CSV er ekki nauðsynleg við keyrslu viðbótar og fylgir ekki handoff-pakkanum.

## 8. Heimilismeðlimir og tilkynningatæki

Sækja sjálfkrafa `person.*`, tiltæk `zone.*`, HA Users (samkvæmt heimildum) og **bæði notify entities og notify actions**. `person.*` er staðsetning einstaklings, ekki sjálfstæður tilkynningaviðtakandi. Ekki rugla saman HA User (actor), Person (staðsetning), device tracker og notify entity/action.

Fyrir hvern heimilismeðlim: velja Person og tengdan HA User (þar sem við á), síðan velja eina af þremur stillingum:

- Sjálfvirkt (sjálfgefið): finna möguleg tilkynningatæki út frá device_trackers sem eru tengdir Person, Entity Registry/Device Registry og tiltækum mobile_app tilkynningaþjónustum. Ef eitt samsvarandi tæki finnst, forvelja það; ef fleiri finnast, sýna val á einu eða mörgum; ef ekkert finnst, bjóða handvirkt val. Staðfesta notanda og tæki áður en virkjað er. Ekki giska út frá nafni tracker einu saman eða treysta á að API tenging sé til í öllum uppsetningum.
- Handvirkt: listi yfir öll viðeigandi `notify.*` entities og legacy actions (`notify.mobile_app_*` o.fl.) sem HA skilar; greinileg tegund entity/action, friendly name og auðkenni, multi-select. Aðgreina rétta kallleið (`notify.send_message` fyrir entity ef við á, action fyrir legacy). Sýna ef þjónusta er ótiltæk eða býður ekki upp á aðgerðahnappa.
- Óvirkt: engar staðsetningartilkynningar fyrir viðkomandi.

Prufutilkynning á valin tæki áður en stillingar eru staðfestar; sýna niðurstöðu sendingar (ekki fullyrða móttöku á síma nema staðfest). Notandi getur undanskilið iPad, vinnusíma eða annað tæki. Ef sími skiptist út, uppgötva nýjan valkost og biðja um staðfestingu áður en sjálfvirk sending hefst. Engar tilkynningar á óstaðfest tæki eða alla notendur sjálfkrafa. Stuðningur við iOS og Android; aðrar notify þjónustur ef viðeigandi með capability fallback.

## 9. Tilkynningavél og sjálfvirkar reglur

**Aðeins sá sem er í verslun fær áminningu**, ekki allir heimilismeðlimir. Allir staðfestir viðtakendur geta fengið sín eigin boð þegar þeir fara í verslun. Venjuleg tilkynning, ekki Critical Alert, ekki alarm_stream, ekki bypass á DND/hljóðlausa stillingu. Virða stillingar síma og HA. Þetta er óháð núverandi vatnslekakerfi.

Skilyrði: virkur viðtakandi, virk verslun, sannanleg viðvera í Zone, samfelld dvöl minnst 60 sekúndur, verslun opin, minnst ein ókeypt vara, síðasta boð til viðkomandi fyrir að minnsta kosti 30 mínútum og ekki þegar sent í sömu heimsókn. Staðfesta nýjasta lista og opnun rétt fyrir sendingu. Endurmeta við opnun ef einstaklingur er þegar á svæðinu. Ekki senda í lokunarmínútu, við óþekkta staðsetningu, eða fyrir óstaðfest/óvirk tæki. GPS-flökt og endurræsing mega ekki tvítaka boð. Viðveru- og cooldown-staða á að vera áreiðanleg yfir endurhleðslu; engin þörf á almennri staðsetningarsögu.

Miða boð við virka verslun, sýna nafn verslunar, fjölda vara, nöfn/magn (með skynsamlegri lengdartakmörkun), fyrst vörur sem henta versluninni og fjölda annarra. Dæmi:

> 🛒 Innkaup – Nettó Hrísalundur  
> 3 vörur henta þessari verslun.  
> • Klósettpappír × 2  
> • Handsápa × 1  
> • Þvottaefni × 1  
> 2 aðrar vörur eru á innkaupalistanum.

Aðgerðir „Hefja innkaup“ og „Opna innkaupalista“. Smellur opnar staðbundna, stillanlega dashboard-slóð. iOS/Android hafa mismunandi notification payload; sannreyna núgildandi Companion App leiðir (fyrri YAML notaði iOS `url`, Android `clickAction`). Action event þarf að vera tengt réttum viðtakanda/boði, staðfest og ekki hægt að nota til að hefja session fyrir annan einstakling. Almenn notify entities án slíks stuðnings fá venjuleg textaboð. Engin boð um að innkaupum sé lokið til hinna nema nýr eiginleiki verði samþykktur.

| Regla | Sjálfgefið |
|---|---|
| Tilkynningar við fyrstu uppsetningu | Óvirkar þar til rétt tæki/verslanir staðfest |
| Viðvera | 60 sekúndur |
| Bil milli boða | 30 mínútur á einstakling |
| Sama heimsókn | Mest eitt boð |
| Opnun og ókeyptar vörur | Bæði nauðsynleg |
| Critical Alert | Nei |
| Lokun session eftir brottför | 5 mínútur |
| Hámark session | 120 mínútur |
| Afturköllun | 24 klst. |
| Saga | Síðustu 30 kaup á fastri vöru |
| Min. kaup fyrir ábendingu | 4 á ólíkum dögum |
| Ábendingarþröskuldur | 85% |
| Zone-radíus | 40 m fyrir ný Zones |

## 10. Tæknileg útfærsla, migration og prófanir

### Arkitektúr (tillaga til að útfæra, ekki fyrirliggjandi API)

- `custom_components/heimilisinnkaup/`: manifest, config flow/options flow, HA integration lifecycle, þýðingar, coordinator/service logic, staðbundin geymsla, websocket/API, Zone og notification adapter, sensor, frontend resource og JS kort. Aðskilinn domain-kjarni, prófanlegur án HA. HACS integration repository layout samkvæmt gildandi kröfum.
- Eitt integration instance með versionaðri gagnageymslu (HA `Store` eða samsvarandi opinber leið) og migration schema. Örugg/atómísk vistun, asyncio lock, revision checks, staðfest gögn áður en þau birtast. Ekki skrifa beint í HA registry/.storage skrár. Geyma timestamps með tímabelti, meta opnun í HA staðartíma.
- Stöðug ID fyrir vöru, flokk, verslun, beiðni og kaupfærslu. Zone entity ID og notify IDs eru tengingar sem hægt er að breyta. Notendaauðkenni úr staðfestu backend context; frontend payload má ekki ráða aðgangi eða actor. HA WebSocket subscription eða sambærileg örugg rauntímatenging. Unsubscribe og afskrá listeners við unload; ekki tvíkeyra automations við reload.
- Admin-only stillingar og flutningur/endurheimt. Staðfestir notendur sameiginlegs heimilislista mega gera daglegar aðgerðir. Escape-a user texta og validate-a JSON/YAML. Ekki geyma persónugögn eða ítarlega kaupsögu í sensor attributes sem fara óþarflega í Recorder. Sensor miðlar aðeins stöðu/teljara og nauðsynlegum samhæfnisgögnum.
- HACS dreifing á bæði backend og korti, með skýrri uppsetningu/visual card editor, uppfærslu og fjarlægingu. GitHub README, leyfi, changelog, CI/tests, hacs.json eftir þörfum. Engin sjálfvirk birting. Þýðingar fyrir `is` og `en`.

### Samhæfni við eldra kerfi (valfrjálst flutningsflæði)

Opinber viðbót virkar frá grunni. Sérstakur opt-in migration úr gamla YAML/Local To-do kerfinu fyrir upphaflega heimilið: nota `todo.get_items` (completed og needs_action eftir því sem HA styður) á `todo.heimilisvorur`, varðveita virkar beiðnir og síðasta kaupdag úr description. Eldri kerfi geta verið með helpers; lesa raunveruleg gögn áður en flutningsleið er ákveðin. Notandinn hefur ekki sett Innkaup V2 upp; ekki gera ráð fyrir að gögnin séu öll til. Ekki finna upp kaupendur, magn eða tímastimpla. Migration skal vera idempotent með forsýningu, afriti og staðfestingu. Aldrei eyða gömlum lista eða slökkva á eldri automations sjálfkrafa.

Varðveita `sensor.heimilisvorur` sem fjölda ókeyptra vörutegunda (ekki summa magns) svo teljari á Innkaupatakka núverandi mælaborðs virki. Forðast entity_id árekstur við gamla template sensor. Þarf að prófa raunveruleg bindings/states í RAW áður en uppfært. Einkaleg dashboard-samþætting er seinni áfangi; byggja á nýjustu raunverulegu RAW skránni, ekki giska. Aðrar síður, nav-stika, Meira og vatnslekakerfi eru utan umfangs. Kiosk Mode er útlitsstilling, ekki öryggisvörn. Nákvæm einkastilling er í `private_import/NOTES.md`.

### Prófunar- og samþykktarskilyrði

- Einingapróf fyrir request/edit/cancel/purchase, quantity, batch purchase, concurrency, undo (24 klst., ný beiðni, tímabundin vara, gömul saga), stock hints og stöðug ID við endurnefningu.
- Vikuleg opnun: allir sjö dagar, lokaður dagur, 24/7, opnun og lokun á mörkum, miðnætti, röng tímagildi, óvirk verslun. **Fjarlægja eldri exceptions stuðning og próf fyrir hátíðaropnun; prófa að ekkert dagsetningarflæði sé í UI eða runtime.**
- Catalog schema: 122 einstök ID, 8 keðjur, gild hnit, 7 dagar per verslun, 40 m; samræmi milli gagnaskrár og runtime. Public release gating fyrir 17 óstaðfest hnit og heimildaupplýsingar.
- Zone: velja sveitarfélag, Höfuðborgarsvæðið saman, handvirkt val, preview, nýtt Zone, endurnýta eldra, varðveita radíus, alias/óljós samsvörun, skörun, tvítekin keyrsla, villumeðhöndlun, engin óumbeðin eyðing.
- Notify: auto/manual/off, person með eitt/mörg/engin tæki, óstaðfest tæki, val á entity og action, prufutilkynning, skipti um síma, iOS/Android, venjuleg boð, deep link, aðgerðahnappur, 60 sek./30 mín., sama heimsókn, engar vörur, verslun lokuð/opnar á meðan viðvera stendur, GPS-flökt, óþekkt staðsetning, skörun, restart/reload.
- Innkaupastilling: start/stop, tvær samtímis sessions, 5 mín. brottför, 2 klst., endurræsing, engin sjálfvirk kaup.
- Persistence: vista/endurhlaða, restart, uppfærsla schema, afrit/endurheimt, réttur actor og admin réttindi, samtímis breytingar, engin óheimil aðgerð úr WebSocket/API.
- Frontend: öll þrjú view, magn, athugasemd, kjörverslun, tímabundin vara, batch staðfesting, afturköllun, kaup­saga, stillingaflæði, admin/almennur notandi, íslenska/enska, ljós/dökk þemu, sími/spjaldtölva/skjáborð. Engir sýnigagnateljarar í raunútgáfu.
- Full HA integration prófun (fresh install, reload, update, uninstall, HACS, kort), svo raunveruleg prófun á einkauppsetningu þegar notandi samþykkir. Ekki lýsa hreinum Python prófum sem raunverulegum HA prófum. Staðsetningarvirkni 40 m óprófuð á staðnum.

### Fyrirhugaðir þróunaráfangar

| Áfangi | Afhending |
|---|---|
| 0.0.1 | Fyrirliggjandi óháður Python-kjarni (13 próf) og 122 færslna draft catalog |
| 0.1 | Integration scaffold, validation/schema, persistence, vörur/flokkar, identity/API |
| 0.2 | Verslanaskrá og Zone UI/import, vikulegir tímar, person/notify discovery, notification engine |
| 0.3 | Fullt sérhannað kort og stillingaflæði, is/en |
| 0.4 | Session, batch og afturköllun, samstilling og edge cases |
| 0.5 | Kaupsaga, ábendingar, import/export og migration |
| 1.0 | Full samþykktarprófun, gögn og leyfi yfirfarin, HACS-ready release |

Áfangar eru skipulagstillaga, ekki loforð um þegar gefnar út útgáfur. Ekki krefja notanda um að setja inn allar milliversjónir.

## 11. Fyrirliggjandi skrár, takmarkanir og öryggi

- `source/core.py` og `tests/test_core.py`: óbreytt afrit af sjálfstæða prototype 0.0.1. `python -m unittest discover -s tests -v` keyrt við þessa afhendingu: **13/13 standast**. Kjarninn styður basic vörur, beiðnir, breytingar, kaup, undo, saga, ábendingar, kjörverslun, tíma og einföld reminder-skilyrði. Engin HA imports, integration, raunveruleg persistence, UI, sessions, batch, zone import, discovery eða notify engine. Gildandi hönnun krefst þess að uppfæra legacy `exceptions` og `test_exception_and_midnight`; ekki láta þau ráða nýju hönnuninni.
- `data_draft/heimilisinnkaup_verslunarskra_hnit_40m.json`: nákvæm nýjasta skrá úr fyrri vinnu, með uppruna og release flags. Hnit og vikudagar til staðar; engin raunveruleg Zone-stofnun framkvæmd.
- `private_import/`: eingöngu staðbundnar stillingar upphaflega heimilisins. **Ekki commit-a, setja í opinbert repo, logs, fixture, skjáskot eða release.** Þessi mappa og `data_draft/` eru í `.gitignore`; ekki nota `git add -f` til að sniðganga. Fjarlægja úr opinberum ZIP/release artefacts líka. Private verslunar-YAML hefur verið hreinsað af eldri hátíðarundantekningum; ekki annars breytt opnunartímum.
- GitHub repo hefur ekki verið stofnað. Leyfi, frontend distribution og nákvæm HA-version compatibility eru óákveðin. Fyrirliggjandi kóði er ekki HACS-ready. Opinber gagnaskrá krefst endurdreifingaryfirferðar.
- Upprunalegt RAW mælaborð, HMS CSV og aðrar óskyldar heimilisstillingar fylgja ekki. Sækja nýjustu RAW frá notanda þegar raunveruleg samþætting er gerð. Ekki reyna að breyta öðrum kerfum.

Gagnlegar opinberar tæknilegar heimildir til að staðfesta þegar forritað er:
- https://www.hacs.xyz/docs/publish/integration/
- https://developers.home-assistant.io/docs/config_entries_config_flow_handler/
- https://developers.home-assistant.io/docs/frontend/custom-ui/custom-card/
- https://www.home-assistant.io/integrations/zone/
- https://www.home-assistant.io/integrations/person/
- https://www.home-assistant.io/integrations/notify/
- https://companion.home-assistant.io/docs/notifications/notifications-basic/

**Endanlegt markmið:** íslenskt, staðbundið innkaupakerfi sem nýr HA notandi getur sett upp og notað í UI án YAML, velur sveitarfélag, stofnar/endurnýtir aðeins valin verslunarsvæði, velur tilkynningatæki, heldur utan um sameiginleg innkaup og varðveitir kaupsögu. Einn fullbúinn pakki þegar prófanir hafa tekist; ekkert er sett upp hjá notanda í þessari afhendingu.
