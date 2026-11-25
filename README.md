# Monitor motor – VW Golf VI 1.6 TDI CR (CAYC)

Panou de monitorizare în timp real pentru filtrul de particule (DPF), turbină,
injecție/rampă, motor și partea electrică. Rulează local pe Windows, în browser.
Fiecare valoare are praguri de referință, culoare de stare și o explicație.
Panoul face și verificări combinate, de exemplu presiunea turbo specificată
față de cea reală, funinginea măsurată față de cea calculată sau dezechilibrul
dintre injectoare.

## Pornire

Dublu-click pe **`start.bat`**. Se deschide `http://localhost:8765`.
(Necesită Python 3, care e deja instalat.)

## Surse de date

### 1. Cablul VCDS – log live (recomandat)
Cablul VCDS e blocat pe VCDS și nu poate fi folosit direct de alte programe.
Aplicația citește în timp real fișierul de log pe care îl scrie VCDS:

1. În VCDS: **Selectare → 01 Electronică motor → Valori măsurate avansate**
2. Bifează valorile (lista de mai jos)
3. Apasă **Log → Start**
4. În panou: **Conexiune → Cablu VCDS – log live → Conectează**

Folderul implicit este `C:\Ross-Tech\VCDS-ROJ\Logs` și e detectat automat.

**Valori recomandate de bifat în VCDS** (cu cât bifezi mai puține, cu atât se actualizează mai repede, așa că poți face seturi separate pe zone):

| Zonă | Valori |
|---|---|
| DPF | Masa de funingine calculată, Masa de funingine măsurată, Presiune diferențială filtru, Temperatură gaze înainte de filtru (senzor 3), după filtru (senzor 4), Distanța de la ultima regenerare, Stare regenerare, Masa de cenușă |
| Turbo | Presiune supraalimentare specificată + reală, Masă aer specificată + reală, Poziție/comandă turbină, EGR, Temperatură gaze senzor 1 |
| Injecție | Presiune rampă specificată + reală, Abatere cantitate injectată cil. 1–4, Cantitate injectată, Temperatură combustibil |
| Motor | Turație, Temperatură lichid răcire, Temperatură ulei, Tensiune borna 30 |

Dacă o valoare nu e recunoscută automat, apare jos la **„Alte valori”** și o poți
asocia manual din listă. Asocierea se salvează.

### 2. Redare log VCDS salvat
Analizezi un drum înregistrat anterior. Folderul `samples\` conține un log demo.

### 3. Adaptor ELM327 (USB)
Doar cu un adaptor ELM327 sau OBDLink, nu cu cablul VCDS. Aici primești doar
valorile OBD standard (turație, temperaturi, MAP, MAF, presiune rampă și,
dacă ECU le suportă, presiune DPF și temperaturi de evacuare) plus codurile de
eroare OBD. Funinginea DPF și corecțiile injectoarelor nu sunt disponibile pe OBD standard.

### 4. Simulator
Date demo cu scenarii de defect: DPF încărcat, subalimentare, injector defect,
alternator.

## Erori
Butonul **⚠ Erori** din bara de sus arată codurile de eroare din toate modulele
mașinii, grupate pe module. Pentru fiecare cod vezi:
- gravitatea;
- dacă e intermitent;
- kilometrajul la care a apărut;
- o explicație cu ce trebuie verificat;
- condițiile din momentul apariției.

Cu cablul VCDS, erorile se iau din raportul **Auto-Scan** salvat de VCDS în
`C:\Ross-Tech\VCDS-ROJ\Scans`. Rulează Auto-Scan → Start → Salvează, iar raportul
apare automat în aplicație. Cu ELM327 se citesc și codurile OBD direct.
Aplicația doar citește erorile, nu le șterge. Ștergerea se face din VCDS.

## Înregistrare
Butonul **● Înregistrează** salvează toate valorile în `recordings\sesiune_*.csv`
(separator `;`, se deschide în Excel).

## Praguri
Toate pragurile sunt în **`web\params.js`**, comentate. Le poți modifica și dai
refresh în browser. Sunt orientative pentru CAYC. Limitele exacte (de exemplu
pragul de funingine la care pornește regenerarea) sunt în ECU.

## Fișiere
- `server.py`: serverul local (doar biblioteca standard Python)
- `sources.py`: simulator și cititor de log VCDS
- `elm327.py`: comunicarea cu ELM327 (are nevoie de `pyserial`)
- `mapping.py`: recunoașterea numelor de valori (RO/EN/DE) și conversia unităților
- `web\`: interfața (`params.js` = praguri și explicații)
