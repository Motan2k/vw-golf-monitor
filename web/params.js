/* =====================================================================
   PRAGURI DE REFERINȚĂ – VW Golf VI 1.6 TDI CR, cod motor CAYC (EDC17C46)
   ---------------------------------------------------------------------
   Poți modifica liber valorile de aici (salvezi fișierul și dai refresh).

   bands: listă crescătoare de intervale. Fiecare bandă se aplică pentru
          valori < `to`. Ultima bandă (fără `to`) prinde restul.
   s:     'ok' (verde) | 'info' (albastru) | 'warn' (portocaliu) | 'bad' (roșu)
   ctx:   praguri alternative, folosite când motorul e într-un anumit regim.
          Se ia primul context activ, în ordinea scrisă. Contexte posibile:
            off      – motor oprit (turație < 400)
            idle     – ralanti (turație < 1100, mașina pe loc)
            idleWarm – ralanti cu motorul cald (≥ 80 °C)
            notIdleWarm – orice altceva decât ralanti cald
            running  – motor pornit
            load     – sarcină (turație > 1800 și pedală > 50 %)
            regen    – regenerare DPF activă
   abs:   true = pragurile se aplică pe valoarea absolută (ex. corecții ±)

   Valorile sunt orientative, adunate din documentația de service și din
   experiența practică pentru motoarele 1.6/2.0 TDI CR. Valorile exacte
   (ex. limita de funingine la care pornește regenerarea) sunt în ECU.
   ===================================================================== */

window.GROUPS = [
  { id: 'dpf',   name: 'Filtru de particule (DPF)', icon: '◎' },
  { id: 'turbo', name: 'Turbină & admisie aer',     icon: '⟳' },
  { id: 'inj',   name: 'Injecție & rampă',           icon: '⋔' },
  { id: 'motor', name: 'Motor & temperaturi',        icon: '▣' },
  { id: 'elec',  name: 'Electric & condiții',        icon: 'ϟ' },
];

window.PARAMS = [
  // ---------------------------------------------------------------- DPF
  { id: 'dpf_soot_calc', group: 'dpf', name: 'Funingine DPF (calculată)', unit: 'g', min: 0, max: 50, dec: 1, key: true,
    bands: [
      { to: 17, s: 'ok',   t: 'Încărcare mică – filtrul este curat' },
      { to: 24, s: 'info', t: 'Încărcare medie – regenerarea va porni la următorul drum mai lung' },
      { to: 32, s: 'warn', t: 'Necesită regenerare: condu 20–30 min continuu la 2500–3000 rpm (autostradă, treaptă mai mică)' },
      { to: 40, s: 'warn', t: 'Foarte încărcat – recomandat regenerare de service (VCDS: Basic Settings)' },
      { s: 'bad', t: 'Peste 40 g – risc de colmatare. Peste ~45 g nu forța regenerarea fără verificare (risc de fisurare a filtrului)' },
    ],
    help: 'Masa de funingine estimată de ECU pe baza modelului de funcționare (consum, regim, timp). ECU pornește regenerarea automată în jur de 22–25 g. Comparat cu valoarea „măsurată” arată dacă senzorul de presiune diferențială și filtrul sunt în regulă.' },

  { id: 'dpf_soot_meas', group: 'dpf', name: 'Funingine DPF (măsurată)', unit: 'g', min: 0, max: 50, dec: 1,
    bands: [
      { to: 17, s: 'ok',   t: 'Încărcare mică' },
      { to: 24, s: 'info', t: 'Încărcare medie' },
      { to: 32, s: 'warn', t: 'Necesită regenerare' },
      { to: 40, s: 'warn', t: 'Foarte încărcat – regenerare de service' },
      { s: 'bad', t: 'Critic – risc de colmatare' },
    ],
    help: 'Masa de funingine calculată din presiunea diferențială pe filtru (senzor G450). O diferență mare față de valoarea calculată indică senzor defect, furtune fisurate/înfundate sau filtru deteriorat.' },

  { id: 'dpf_dp', group: 'dpf', name: 'Presiune diferențială DPF', unit: 'mbar', min: -20, max: 300, dec: 0, key: true,
    ctx: {
      off:  [ { to: -5, s: 'warn', t: 'Negativ cu motorul oprit – senzor decalibrat (adaptează-l în VCDS)' },
              { to: 6, s: 'ok', t: 'Normal cu motorul oprit (≈0)' },
              { s: 'warn', t: 'Valoare mare cu motorul oprit – senzor decalibrat/defect' } ],
      idle: [ { to: -5, s: 'warn', t: 'Valoare negativă – furtunele senzorului inversate/fisurate sau senzor defect' },
              { to: 15, s: 'ok', t: 'Normal la ralanti (sub 15 mbar)' },
              { to: 30, s: 'warn', t: 'Ridicat la ralanti – filtru încărcat' },
              { s: 'bad', t: 'Foarte ridicat la ralanti – filtru înfundat sau colmatat cu cenușă' } ],
    },
    bands: [
      { to: -5, s: 'warn', t: 'Valoare negativă – furtunele senzorului inversate/fisurate sau senzor defect' },
      { to: 100, s: 'ok', t: 'Normal în mers' },
      { to: 200, s: 'warn', t: 'Ridicat sub sarcină – filtru încărcat' },
      { s: 'bad', t: 'Peste 200 mbar – filtru înfundat; motorul poate intra în regim de avarie' },
    ],
    help: 'Diferența de presiune între intrarea și ieșirea filtrului. Crește cu debitul de gaze (turația și sarcina) și cu încărcarea filtrului. Referință: ralanti cald < 15 mbar; accelerare plină la 3000+ rpm de obicei sub 100–150 mbar cu filtrul curat.' },

  { id: 'egt_dpf_in', group: 'dpf', name: 'Temp. gaze înainte de DPF', unit: '°C', min: 0, max: 800, dec: 0, key: true,
    ctx: {
      regen: [ { to: 500, s: 'warn', t: 'Regenerare activă dar temperatura e prea mică – condu mai susținut (2500+ rpm)' },
               { to: 700, s: 'ok', t: 'Regenerare în curs – temperatură corectă (550–650 °C)' },
               { s: 'bad', t: 'Prea fierbinte în regenerare – risc de deteriorare a filtrului' } ],
    },
    bands: [
      { to: 150, s: 'info', t: 'Evacuare rece – filtrul nu se poate curăța pasiv' },
      { to: 600, s: 'ok', t: 'Normal în funcționare' },
      { to: 700, s: 'info', t: 'Temperatură mare – probabil regenerare sau sarcină susținută' },
      { to: 750, s: 'warn', t: 'Foarte fierbinte' },
      { s: 'bad', t: 'Peste 750 °C – risc de deteriorare a filtrului/catalizatorului' },
    ],
    help: 'Temperatura gazelor la intrarea în filtru (senzor G495). În regenerare ECU o ridică la ~600 °C prin post-injecție ca să ardă funinginea.' },

  { id: 'egt_dpf_out', group: 'dpf', name: 'Temp. gaze după DPF', unit: '°C', min: 0, max: 800, dec: 0,
    bands: [
      { to: 650, s: 'ok', t: 'Normal' },
      { to: 750, s: 'warn', t: 'Temperatură ridicată după filtru' },
      { s: 'bad', t: 'Peste 750 °C – posibilă ardere necontrolată în filtru' },
    ],
    help: 'Temperatura după filtru (senzor G648). În regenerare poate fi mai mare decât cea de la intrare (funinginea arde în filtru).' },

  { id: 'dpf_ash', group: 'dpf', name: 'Cenușă în DPF', unit: 'g', min: 0, max: 100, dec: 1,
    bands: [
      { to: 40, s: 'ok', t: 'Nivel de cenușă normal' },
      { to: 60, s: 'info', t: 'Cenușă moderată – normal la kilometraj mare' },
      { to: 75, s: 'warn', t: 'Cenușă mare – filtrul se apropie de sfârșitul duratei de viață' },
      { s: 'bad', t: 'Filtru plin de cenușă – necesită curățare profesională/înlocuire' },
    ],
    help: 'Cenușa (din uleiul ars) NU se elimină prin regenerare, doar prin curățare/înlocuire. Folosește ulei VW 507.00 (low-SAPS). Limita exactă depinde de filtru – pragurile de aici sunt orientative.' },

  { id: 'dpf_km_since_regen', group: 'dpf', name: 'Km de la ultima regenerare', unit: 'km', min: 0, max: 1200, dec: 0,
    bands: [
      { to: 700, s: 'ok', t: 'Normal (regenerare la ~300–700 km, în funcție de stil)' },
      { to: 1000, s: 'info', t: 'Interval lung – verifică funinginea' },
      { s: 'warn', t: 'Regenerare întârziată – multe drumuri scurte? Fă un drum lung de 30 min' },
    ],
    help: 'Distanța parcursă de la ultima regenerare reușită. Dacă scade mereu sub ~150 km, regenerările sunt prea dese: senzor de presiune, EGR, injectoare sau termostat.' },

  { id: 'dpf_regen_active', group: 'dpf', name: 'Regenerare DPF', unit: '', min: 0, max: 1, dec: 0, bool: ['Inactivă', 'ACTIVĂ'],
    bands: [
      { to: 0.5, s: 'ok', t: 'Nu are loc regenerare' },
      { s: 'info', t: 'Regenerare în curs – NU opri motorul, continuă drumul 10–15 min (ralanti ușor ridicat, ventilator pornit sunt normale)' },
    ],
    help: 'Starea regenerării filtrului de particule.' },

  // ---------------------------------------------------------------- TURBO
  { id: 'boost_actual', group: 'turbo', name: 'Presiune turbo (reală)', unit: 'mbar', min: 900, max: 2800, dec: 0, key: true, pair: 'boost_spec',
    ctx: { off: [ { s: 'info', t: 'Motor oprit – presiunea atmosferică' } ] },
    bands: [
      { to: 850, s: 'warn', t: 'Sub presiunea atmosferică – senzor (G31) defect?' },
      { to: 2500, s: 'ok', t: 'În plaja normală (ralanti ~1000, sarcină plină ~2200–2400 mbar absolut)' },
      { to: 2650, s: 'warn', t: 'Presiune foarte mare' },
      { s: 'bad', t: 'Supra-presiune (overboost) – geometria variabilă se blochează închis / N75' },
    ],
    help: 'Presiunea absolută în galeria de admisie (senzor G31). 1000 mbar = presiunea atmosferică. Important e să urmărească valoarea specificată de ECU – vezi verificarea „Turbo: specificat vs real”.' },

  { id: 'boost_spec', group: 'turbo', name: 'Presiune turbo (specificată)', unit: 'mbar', min: 900, max: 2800, dec: 0,
    bands: [ { s: 'info', t: 'Valoarea cerută de ECU' } ],
    help: 'Ce presiune cere ECU în acest moment. Comparată cu presiunea reală.' },

  { id: 'maf_actual', group: 'turbo', name: 'Masă aer (reală)', unit: '', min: 0, max: 900, dec: 0, pair: 'maf_spec',
    bands: [ { s: 'ok', t: 'Vezi verificarea „Debit aer: specificat vs real”' } ],
    help: 'Aerul măsurat de debitmetru (G70). La CAYC în VCDS e în mg/cursă (ralanti ~300–350). Prin OBD standard apare în kg/h (ralanti ~15–25 kg/h).' },

  { id: 'maf_spec', group: 'turbo', name: 'Masă aer (specificată)', unit: '', min: 0, max: 900, dec: 0,
    bands: [ { s: 'info', t: 'Valoarea cerută de ECU' } ],
    help: 'Masa de aer pe care o cere ECU. Diferențele mari indică EGR blocat, debitmetru murdar sau pierderi pe admisie.' },

  { id: 'turbo_vane', group: 'turbo', name: 'Comandă turbină (VTG/N75)', unit: '%', min: 0, max: 100, dec: 0,
    bands: [
      { to: 90, s: 'ok', t: 'Comandă normală' },
      { s: 'info', t: 'Turbina comandată aproape de maxim' },
    ],
    help: 'Cât de tare închide ECU paletele turbinei ca să crească presiunea. Dacă e la maxim și presiunea tot nu se atinge → pierderi pe admisie, geometrie gripată sau turbină uzată.' },

  { id: 'egr_duty', group: 'turbo', name: 'Supapă EGR', unit: '%', min: 0, max: 100, dec: 0,
    bands: [ { s: 'info', t: 'Deschiderea supapei de recirculare' } ],
    help: 'La ralanti și sarcină mică EGR este deschisă (gaze recirculate); la accelerare se închide. Un EGR blocat deschis dă fum, lipsă de putere și regenerări dese.' },

  { id: 'egt_turbo', group: 'turbo', name: 'Temp. gaze înainte de turbo', unit: '°C', min: 0, max: 900, dec: 0,
    bands: [
      { to: 750, s: 'ok', t: 'Normal' },
      { to: 830, s: 'warn', t: 'Temperatură mare la turbină – evită sarcina maximă prelungită' },
      { s: 'bad', t: 'Peste ~830 °C – ECU reduce puterea pentru protecția turbinei' },
    ],
    help: 'Temperatura gazelor la intrarea în turbină (senzor G235).' },

  { id: 'iat', group: 'turbo', name: 'Temperatură aer admisie', unit: '°C', min: -20, max: 100, dec: 0,
    bands: [
      { to: 60, s: 'ok', t: 'Normal' },
      { to: 75, s: 'warn', t: 'Aer cald – intercooler ineficient sau murdar' },
      { s: 'bad', t: 'Aer foarte cald – pierdere de putere, verifică intercoolerul' },
    ],
    help: 'Temperatura aerului în admisie (după intercooler). Cu cât e mai rece, cu atât motorul primește mai mult oxigen.' },

  // ---------------------------------------------------------------- INJECTIE
  { id: 'rail_actual', group: 'inj', name: 'Presiune rampă (reală)', unit: 'bar', min: 0, max: 1800, dec: 0, key: true, pair: 'rail_spec',
    ctx: {
      off:  [ { s: 'info', t: 'Motor oprit' } ],
      idle: [ { to: 200, s: 'warn', t: 'Prea mică la ralanti (normal ~230–330 bar) – pompă, regulator de presiune sau retur mare la injectoare' },
              { to: 400, s: 'ok', t: 'Normal la ralanti' },
              { s: 'warn', t: 'Mare pentru ralanti' } ],
    },
    bands: [
      { to: 150, s: 'warn', t: 'Presiune foarte mică cu motorul pornit' },
      { to: 1650, s: 'ok', t: 'În plajă normală (max ~1600 bar)' },
      { to: 1750, s: 'warn', t: 'Aproape de limita sistemului' },
      { s: 'bad', t: 'Supra-presiune – regulator/senzor presiune rampă' },
    ],
    help: 'Presiunea motorinei în rampa comună (senzor G247). Trebuie să urmărească strâns valoarea specificată. Diferențele mari la pornire/accelerare indică pompa de înaltă presiune, filtrul de motorină sau injectoare cu retur mare.' },

  { id: 'rail_spec', group: 'inj', name: 'Presiune rampă (specificată)', unit: 'bar', min: 0, max: 1800, dec: 0,
    bands: [ { s: 'info', t: 'Valoarea cerută de ECU' } ],
    help: 'Presiunea cerută de ECU.' },

  ...[1, 2, 3, 4].map(n => ({
    id: `inj_corr_${n}`, group: 'inj', name: `Corecție injector cil. ${n}`, unit: 'mg/cursă', min: -5, max: 5, dec: 2, abs: true, center: true,
    ctx: { notIdleWarm: [ { s: 'info', t: 'Relevant doar la ralanti cu motorul cald (≥80 °C), fără consumatori' } ] },
    bands: [
      { to: 1.0, s: 'ok', t: 'Foarte bun' },
      { to: 2.0, s: 'ok', t: 'Normal' },
      { to: 3.0, s: 'warn', t: 'La limită – injector uzat sau compresie mai slabă pe acest cilindru; monitorizează' },
      { s: 'bad', t: 'În afara limitei – verifică injectorul (test de retur) și compresia cilindrului' },
    ],
    help: `Corecția de cantitate pe care ECU o aplică cilindrului ${n} pentru un mers liniștit la ralanti. Valoare pozitivă = cilindrul primește mai multă motorină (produce mai puțin), negativă = mai puțină. Ideal între ±1,5 mg; limita uzuală ±3 mg.`,
  })),

  { id: 'inj_qty', group: 'inj', name: 'Cantitate injectată', unit: 'mg/cursă', min: 0, max: 50, dec: 1,
    ctx: {
      off: [ { s: 'info', t: 'Motor oprit' } ],
      idleWarm: [ { to: 3, s: 'warn', t: 'Neobișnuit de mică la ralanti' },
                  { to: 8.5, s: 'ok', t: 'Normal la ralanti cald (~4–8 mg)' },
                  { to: 11, s: 'warn', t: 'Mare la ralanti – consumatori porniți, frecări, injectoare sau compresie' },
                  { s: 'bad', t: 'Foarte mare la ralanti – problemă mecanică sau de injecție' } ],
    },
    bands: [ { s: 'info', t: 'Cantitatea de combustibil pe cursă' } ],
    help: 'Cantitatea de motorină injectată pe ciclu. La ralanti cald, fără consumatori, este o măsură a „sănătății” generale a motorului (frecări, compresie).' },

  { id: 'fuel_temp', group: 'inj', name: 'Temperatură motorină', unit: '°C', min: -20, max: 100, dec: 0,
    bands: [
      { to: 70, s: 'ok', t: 'Normal' },
      { to: 85, s: 'warn', t: 'Motorină fierbinte – ECU poate reduce puterea' },
      { s: 'bad', t: 'Prea fierbinte' },
    ],
    help: 'Temperatura combustibilului (senzor G81).' },

  { id: 'fuel_rate', group: 'inj', name: 'Consum instantaneu', unit: 'L/h', min: 0, max: 20, dec: 1,
    bands: [ { s: 'info', t: 'Consum orar' } ],
    help: 'Consumul de combustibil (L/h). La ralanti cald ~0,5–0,9 L/h.' },

  // ---------------------------------------------------------------- MOTOR
  { id: 'rpm', group: 'motor', name: 'Turație motor', unit: 'rpm', min: 0, max: 5000, dec: 0, key: true,
    bands: [
      { to: 1, s: 'info', t: 'Motor oprit' },
      { to: 700, s: 'warn', t: 'Sub ralanti – ralanti instabil / risc de calare' },
      { to: 4200, s: 'ok', t: 'Normal (ralanti ~820–850 rpm)' },
      { to: 4700, s: 'info', t: 'Turație ridicată' },
      { s: 'warn', t: 'Aproape de limitator' },
    ],
    help: 'Turația motorului. Ralanti normal la CAYC cald: ~820–850 rpm; la rece puțin mai sus. În regenerare ralantiul poate crește la ~900–1000 rpm.' },

  { id: 'coolant', group: 'motor', name: 'Temperatură lichid răcire', unit: '°C', min: -20, max: 130, dec: 0, key: true,
    bands: [
      { to: 40, s: 'info', t: 'Motor rece – evită turațiile mari și sarcina' },
      { to: 80, s: 'info', t: 'Se încălzește' },
      { to: 106, s: 'ok', t: 'Temperatură de lucru normală (85–105 °C)' },
      { to: 112, s: 'warn', t: 'Ridicată – verifică ventilatorul și nivelul lichidului' },
      { s: 'bad', t: 'Supraîncălzire – oprește motorul!' },
    ],
    help: 'Temperatura lichidului de răcire (senzor G62). Dacă în mers pe drum deschis rămâne sub 80 °C, termostatul poate fi blocat deschis – asta crește consumul și înfundă filtrul de particule.' },

  { id: 'oil_temp', group: 'motor', name: 'Temperatură ulei', unit: '°C', min: -20, max: 150, dec: 0,
    bands: [
      { to: 60, s: 'info', t: 'Ulei rece – fără turații mari' },
      { to: 120, s: 'ok', t: 'Normal' },
      { to: 135, s: 'warn', t: 'Ulei fierbinte' },
      { s: 'bad', t: 'Ulei supraîncălzit' },
    ],
    help: 'Temperatura uleiului. Turbina și motorul trebuie solicitate abia după ce uleiul trece de ~60 °C.' },

  { id: 'load', group: 'motor', name: 'Sarcină motor', unit: '%', min: 0, max: 100, dec: 0,
    bands: [ { s: 'info', t: 'Sarcina calculată' } ], help: 'Sarcina calculată de ECU.' },

  { id: 'torque', group: 'motor', name: 'Cuplu', unit: 'Nm', min: 0, max: 300, dec: 0,
    bands: [ { s: 'info', t: 'Cuplul estimat (CAYC: max 250 Nm)' } ], help: 'Cuplul estimat de ECU.' },

  { id: 'accel_pedal', group: 'motor', name: 'Pedală accelerație', unit: '%', min: 0, max: 100, dec: 0,
    bands: [ { s: 'info', t: 'Poziția pedalei' } ], help: 'Poziția pedalei de accelerație.' },

  // ---------------------------------------------------------------- ELECTRIC
  { id: 'battery', group: 'elec', name: 'Tensiune baterie', unit: 'V', min: 10, max: 16, dec: 2, key: true,
    ctx: {
      running: [ { to: 13.2, s: 'bad', t: 'Nu încarcă – alternator/regulator/curea' },
                 { to: 13.6, s: 'warn', t: 'Încărcare slabă' },
                 { to: 14.9, s: 'ok', t: 'Încărcare normală (13,8–14,7 V)' },
                 { to: 15.3, s: 'warn', t: 'Supra-încărcare' },
                 { s: 'bad', t: 'Tensiune periculos de mare – regulator defect' } ],
    },
    bands: [
      { to: 11.8, s: 'bad', t: 'Baterie descărcată' },
      { to: 12.3, s: 'warn', t: 'Baterie parțial descărcată' },
      { s: 'ok', t: 'Baterie bună (12,4–12,8 V cu motorul oprit)' },
    ],
    help: 'Tensiunea la bornă. Cu motor oprit arată starea bateriei, cu motorul pornit arată încărcarea alternatorului. O baterie slabă poate împiedica regenerarea și dă erori aleatorii.' },

  { id: 'speed', group: 'elec', name: 'Viteză', unit: 'km/h', min: 0, max: 200, dec: 0,
    bands: [ { s: 'info', t: 'Viteza vehiculului' } ], help: 'Viteza vehiculului.' },

  { id: 'ambient', group: 'elec', name: 'Temperatură exterioară', unit: '°C', min: -30, max: 50, dec: 0,
    bands: [ { s: 'info', t: 'Temperatura exterioară' } ], help: 'Temperatura mediului.' },

  { id: 'baro', group: 'elec', name: 'Presiune atmosferică', unit: 'mbar', min: 700, max: 1100, dec: 0,
    bands: [
      { to: 750, s: 'warn', t: 'Prea mică – senzor defect?' },
      { to: 1070, s: 'ok', t: 'Normal' },
      { s: 'warn', t: 'Prea mare – senzor defect?' },
    ],
    help: 'Presiunea atmosferică (senzorul din ECU). Comparată cu presiunea turbo cu motorul oprit, trebuie să fie aproape identică (±30 mbar).' },
];
