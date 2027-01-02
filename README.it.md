# ScribeX101

[English](README.md) · **Italiano**

**Un solo programma per Windows che traduce le mod dei giochi Bethesda e le compila.** Apri una mod o una traduzione già iniziata, lavori in una tabella con colori e filtri come quelli di EET4, ti fai aiutare da database e strumenti automatici, poi scrivi una copia tradotta della mod.

Legge e scrive i file sia di EET4 (ESP-ESM Translator) sia di xTranslator: il lavoro già fatto e i tuoi database restano validi.

ScribeX101 **non nasce per sostituire EET4 o xTranslator**. Sono gli strumenti che la community conosce e di cui si fida, e fanno ancora cose che questo programma non fa. ScribeX101 è un modo moderno di fare lo stesso mestiere: il metodo di lavoro classico, in una sola finestra ordinata, con file che passano da un programma all'altro. Usalo da solo o insieme a loro.

**[Scarica ScribeX101 per Windows](https://github.com/XSpettro101X/ScribeX101/releases/latest)**: prendi lo `.zip` sotto *Assets*, estrailo e apri `ScribeX101.exe`. Non c'è niente da installare.

![La finestra di ScribeX101 con una mod di esempio inventata](docs/img/bench-it.png)

*La mod nelle immagini è inventata.*

## Indice

- [Cosa sa fare](#cosa-sa-fare)
- [Giochi supportati](#giochi-supportati)
- [File supportati](#file-supportati)
- [Installazione](#installazione)
- [Per iniziare](#per-iniziare)
- [Il banco di lavoro](#il-banco-di-lavoro)
- [I colori delle righe](#i-colori-delle-righe)
- [Aiuti alla traduzione](#aiuti-alla-traduzione)
- [Database e I miei termini](#database-e-i-miei-termini)
- [Traduzione online](#traduzione-online)
- [Controlli](#controlli)
- [Quando una mod si aggiorna](#quando-una-mod-si-aggiorna)
- [Compilare la mod tradotta](#compilare-la-mod-tradotta)
- [Salvare e scambiare traduzioni](#salvare-e-scambiare-traduzioni)
- [Claude e ChatGPT](#claude-e-chatgpt)
- [Lingue e aspetto](#lingue-e-aspetto)
- [Scorciatoie da tastiera](#scorciatoie-da-tastiera)
- [Se vieni da EET4 o xTranslator](#se-vieni-da-eet4-o-xtranslator)
- [I tuoi dati e la privacy](#i-tuoi-dati-e-la-privacy)
- [Limiti noti](#limiti-noti)
- [Per chi sviluppa](#per-chi-sviluppa)
- [Link utili](#link-utili)
- [Licenza e crediti](#licenza-e-crediti)

## Cosa sa fare

- Apre plugin (`.esp`, `.esm`, `.esl`, e `.omwaddon` e `.omwgame` di OpenMW), traduzioni (`.eet`, `.sst`), menu MCM, installatori FOMOD, i testi `.yaml` delle mod per OpenMW e i testi `.json` delle mod per Oblivion Remastered.
- Tiene aperte fino a **10 mod** in schede.
- Salva il lavoro in `.eet` o `.sst`, ed esporta in `.csv` e nell'XML di xTranslator e di EET4.
- **Compila la mod tradotta**, poi la rilegge per controllare che ogni testo sia al suo posto. L'originale non viene mai sovrascritto.
- Riempie le righe con i database, le righe uguali, le regole e gli schemi imparati dalle tue traduzioni.
- Mostra suggerimenti per ogni riga: testi uguali, testi simili, termini e versioni precedenti.
- Trova codici mancanti, numeri sbagliati, spazi di troppo, sviste e nomi incoerenti.
- Recupera la traduzione quando la mod si aggiorna, e mostra cosa è cambiato nell'originale.
- Traduce con DeepL, oppure ti aiuta a fare copia e incolla con qualunque sito.
- Fa lavorare **Claude e ChatGPT** sulle mod aperte, se glielo permetti.
- Ha l'interfaccia in 11 lingue, con temi e colori da personalizzare.

## Giochi supportati

| Gioco | Provato | Note |
|---|---|---|
| Fallout: New Vegas | sì | |
| Fallout 3 | sì | usa le stesse impostazioni di New Vegas |
| Fallout 4 | sì | plugin normali e localizzati |
| Skyrim | sì | plugin normali e localizzati |
| Skyrim Special Edition | sì | plugin normali e localizzati |
| Starfield | sì | plugin normali e localizzati |
| Fallout 76 | **non su una mod vera** | il programma avvisa prima di compilare |
| Oblivion | sì | poche mod provate, quindi il programma avvisa prima di compilare |
| Oblivion Remastered | solo i file | plugin e file `.json` di MagicLoader di mod vere; mai provato nel gioco |
| Morrowind | sì | il programma avvisa prima di compilare; alcuni nomi non si possono tradurre: vedi [Limiti noti](#limiti-noti) |

«Provato» qui vuol dire che i testi sono stati scritti nella mod e riletti correttamente. Vedi anche [Limiti noti](#limiti-noti).

## File supportati

| File | Si apre | Si salva o si esporta | Si usa come database | Si importa in una mod aperta |
|---|:-:|:-:|:-:|:-:|
| Plugin `.esp` `.esm` `.esl` `.omwaddon` `.omwgame` | ✓ | ✓ (Compila la mod) | | ✓ (copia tradotta) |
| `.eet`, traduzione di EET4 | ✓ | ✓ | ✓ | ✓ |
| `.sst`, dizionario di xTranslator | ✓ | ✓ | ✓ | ✓ |
| `.csv`, foglio di calcolo | | ✓ | ✓ | ✓ |
| `.xml` esportato da xTranslator o EET4 | | ✓ | | ✓ |
| MCM: `.txt` e `config.json` | ✓ | ✓ (Compila la mod) | | |
| FOMOD: `ModuleConfig.xml` e `info.xml` | ✓ | ✓ (Compila la mod) | | |
| OpenMW: `l10n/<mod>/en.yaml` | ✓ | ✓ (Compila la mod) | | |
| Oblivion Remastered: `.json` per MagicLoader | ✓ | ✓ (Compila la mod) | | |
| `.strings` `.dlstrings` `.ilstrings` | letti col loro plugin | ✓ (Compila la mod) | | |

- **I plugin localizzati** tengono i testi in file `.strings` separati. Il programma li legge dalla cartella `Strings` o da un archivio `.ba2` o `.bsa` accanto al plugin, e ne scrive di nuovi nella tua lingua.
- **MCM**: i codici che cominciano con `$` restano come sono, e si traduce solo il testo mostrato al giocatore. La codifica del file viene conservata.
- **FOMOD**: oltre alle descrizioni si leggono anche i nomi di passi, gruppi e opzioni. Percorsi e flag non si toccano.
- **`.yaml` di OpenMW**: Compila la mod scrive il file col nome della tua lingua, per esempio `it.yaml`: mettilo accanto a `en.yaml`, nella stessa cartella `l10n`. I valori fra graffe, come `{name}`, devono restare come sono; commenti e resto del file si conservano.
- **Oblivion Remastered**: i suoi plugin contengono spesso una chiave, come `LOC_FN_Boat`, e il testo sta in un file `.json` della cartella `MagicLoader`. Traduci quel file, metti quello compilato al posto dell'originale e rilancia MagicLoader. Nel plugin le chiavi si vedono ma sono bloccate.

## Installazione

ScribeX101 è un file solo, `ScribeX101.exe`, di circa 40 MB. Funziona su Windows e non installa niente: mettilo dove vuoi e aprilo. Python non serve.

Si prende dall'[ultima versione pubblicata](https://github.com/XSpettro101X/ScribeX101/releases/latest): scarica lo `.zip` sotto *Assets* ed estrailo.

Per aggiornare, sostituisci il vecchio `ScribeX101.exe` con quello nuovo: impostazioni, database e traduzioni restano dove sono. Il programma ti avvisa in basso a destra quando esce una versione nuova.

La versione 0.8.0 e quelle precedenti tenevano impostazioni e database in un formato più vecchio. Una versione più nuova li converte al primo avvio, in qualche secondo se i database sono grandi, e lascia una copia datata delle impostazioni nella cartella dei dati. Da lì in poi usa solo la versione nuova.

Il programma **non ha ancora la firma digitale**, quindi al primo avvio Windows può mostrare l'avviso di SmartScreen. Se ti fidi della provenienza del file, scegli **Ulteriori informazioni › Esegui comunque**. Se è attivo Smart App Control, Windows può bloccare il programma senza offrire quella scelta.

## Per iniziare

1. **Apri** una mod, o una traduzione che avevi iniziato. Puoi anche trascinare il file sulla finestra.
2. Controlla le due lingue sotto il nome della mod. Si cambiano in **File › Impostazioni**.
3. Se hai dei database aggiungili in **Database**, poi premi **Riempi da solo**.
4. Scegli una riga, scrivi la traduzione in basso e premi **Ctrl+Invio**. La riga viene validata e si passa alla successiva.
5. Premi **Controlla** per cercare gli errori comuni.
6. **Salva**, per continuare un altro giorno.
7. Premi **Compila la mod** per scrivere la mod tradotta, in una cartella diversa da quella dell'originale.
8. Lascia il nome del file com'è e metti il file nuovo nella cartella `Data` del gioco, al posto dell'originale. **Tieni una copia dell'originale.** Dai plugin localizzati escono file `.strings`, che vanno in `Data\Strings`.

**Salva e Compila la mod sono due cose diverse.** Salva conserva il lavoro in un file di traduzione. Compila la mod scrive il file che userà il gioco.

## Il banco di lavoro

- **Colonne**: Gruppo, ID, EDID, Campo, Originale, Traduzione e Origine. Un clic sull'intestazione ordina; al terzo clic torna l'ordine della mod.
- **✓ su ogni riga**: un clic valida la riga, un altro toglie la validazione.
- **Origine** dice da dove viene ogni traduzione: scritta a mano, un database, il glossario, DeepL, un assistente, un file importato. Il programma la ricorda sul tuo computer, perché `.eet` e `.sst` non hanno un posto dove tenerla. Le righe tradotte prima o altrove restano vuote.
- **Una casella di filtro sopra ogni colonna.** Più filtri valgono insieme, e la gomma li toglie tutti.
- **Pulsanti dei colori**: un clic nasconde o mostra un colore. Il doppio clic lascia solo quello.
- **Gruppi a sinistra**: armi, libri, missioni, dialoghi e così via, ognuno col conteggio delle righe validate e totali.
- **Casella di ricerca**: cerca nell'originale, nella traduzione e nel nome del record.
- **Riquadri in basso**: originale a sinistra, traduzione al centro, suggerimenti a destra. Se manca un codice o un numero compare sopra la traduzione, e un clic lo inserisce.
- **Schede**: fino a 10 mod aperte. Ognuna conserva i suoi filtri, la riga scelta e le modifiche da annullare. Con una mod sola la barra delle schede non si vede.
- **Annulla e Ripeti** valgono per ogni modifica alle traduzioni, comprese quelle automatiche, che contano come un passo solo.

La ricerca e i filtri delle colonne accettano queste forme:

| Scrivi | Vedi |
|---|---|
| `ferro` | le righe che contengono «ferro» |
| `!ferro` | le righe senza «ferro» |
| `=Ferro` | le righe che sono esattamente «Ferro» |
| `ferro \|\| acciaio` | le righe con una delle due parole |
| `ferro && spada` | le righe con tutte e due |

**Sostituisci** (Ctrl+H) cambia le parole nelle traduzioni mostrate. Può distinguere le maiuscole e usare espressioni regolari, e prima della conferma dice quante righe cambieranno.

## I colori delle righe

I colori seguono quelli di EET4, con tinte più morbide perché il testo resti leggibile.

| Colore | Significato | Va nella mod |
|---|---|---|
| Sfondo del tema | da tradurre | no, resta il testo originale |
| Arancione | tradotta, da rivedere | sì |
| Verde | validata da una persona | sì |
| Rosso | sospetta | solo se lo chiedi |
| Rosa | dal tuo database | solo se lo chiedi |
| Verde chiaro | da una mod tradotta | solo se lo chiedi |
| Azzurro | tradotta in automatico | solo se lo chiedi |
| Magenta | uguale all'originale | solo se lo chiedi |
| Blu | tradotta online | solo se lo chiedi |
| Giallo | uguale a parte la punteggiatura | solo se lo chiedi |
| Ciano | da un testo identico | solo se lo chiedi |
| Viola | sorgente degli script, da consultare | no |

I colori meno comuni arrivano dai file `.eet` fatti con EET4 e vengono conservati. Ciò che ScribeX101 riempie da solo diventa **arancione**, perché qualcuno deve ancora leggerlo. Le righe degli script restano nascoste finché non accendi il loro colore.

## Aiuti alla traduzione

**Riempi da solo** (il pulsante in alto, oppure F5 per le righe scelte) cerca la traduzione in:

- il glossario della mod;
- le righe uguali già tradotte nella mod;
- i tuoi database attivi, nell'ordine che hai deciso;
- le tue regole;
- gli schemi imparati dalla mod.

Può accettare anche testi diversi solo nei numeri («Level 5 Guard» vale anche per «Level 8 Guard», col numero giusto), oppure solo nelle maiuscole e nella punteggiatura finale. I database degli altri giochi si usano solo se metti la spunta. Le righe riempite così non diventano mai validate. Se preferisci farne a meno, spegnilo in **File › Impostazioni**: spariscono il pulsante, le voci nei menu e F5, e nemmeno gli assistenti possono usarlo.

**Glossario della mod.** Decidi una volta come si chiama qualcosa in questa mod, e quali nomi restano come sono: basta lasciare vuota la traduzione. Si apre da **Strumenti › Glossario di questa mod**, oppure selezioni il termine e premi Ctrl+Maiusc+G. Viene prima di tutto nei suggerimenti e in Riempi da solo, DeepL lo rispetta e **Controlla** elenca le righe che non lo seguono. Ogni mod ha il suo, uno per coppia di lingue.

**Schemi imparati.** Se hai tradotto allo stesso modo «Pistol Scope», «Rifle Scope» e «Shotgun Scope», gli altri mirini seguono. Servono almeno tre esempi concordi. Tutto avviene sul tuo computer, senza IA e senza connessione. Il genere può ancora essere sbagliato («robusto» al posto di «robusta»), quindi rileggi i risultati.

**Regole.** Una regola traduce i testi che seguono uno schema: `Scroll of {x}` diventa `Pergamena di {x}`. La parte variabile si traduce coi database e col resto della mod. Se le parti variabili sono più d'una si usano `{x1}` e `{x2}`. Si possono importare i file `TradAuto*.xml` di EET4.

**Suggerimenti**, accanto alla traduzione: testi uguali, testi simili con la percentuale, termini contenuti nella riga, schemi imparati e versioni precedenti. Un clic usa il suggerimento, o inserisce il termine dove si trova il cursore.

**Righe uguali.** Quando traduci una riga, quelle da tradurre con lo stesso originale possono ricevere lo stesso testo. Puoi disattivarlo, o farlo a mano con Ctrl+F6.

## Database e I miei termini

Un database è una raccolta di traduzioni pronte, come i testi ufficiali di un gioco. **ScribeX101 non ne contiene**, perché quei testi appartengono ai loro proprietari. Aggiungi i file che hai già:

- i `BDD_*.eet` nella cartella `BDD` di EET4;
- i dizionari `.sst` di xTranslator;
- file `.csv`;
- le tue traduzioni finite.

Aggiungere un database grande richiede qualche secondo, solo la prima volta. Poi puoi accenderlo o spegnerlo, cambiare la precedenza, cercarci dentro (F3), correggere le voci ed esportarlo: la finestra si apre nella cartella dei database di ScribeX101, `%APPDATA%\ScribeX101\databases`. Non c'è un limite a quanti ne puoi aggiungere.

**I miei termini** è il tuo database personale, uno per ogni coppia di lingue. Aggiungi le righe con Ctrl+F10, oppure lascia che il programma aggiunga tutte quelle che validi.

## Traduzione online

**Traduci online** funziona in due modi:

- **DeepL**, con la tua chiave API, gratuita o a pagamento. Prima dell'invio il programma mostra quanti caratteri userà. Puoi verificare la chiave e vedere il consumo del mese.
- **Qualunque sito**: il programma prepara il testo numerato da copiare, tu lo incolli nel sito che preferisci e poi riporti qui il risultato.

Con DeepL, i codici come `<Alias=Player>`, `%s` e `[pagebreak]` e i termini del glossario vengono protetti. Se tornano rovinati, la riga resta esclusa e viene contata. Le righe tradotte restano da rivedere.

## Controlli

**Controlla** (F7) esamina le righe tradotte e raggruppa ciò che trova:

| Controllo | Cosa trova |
|---|---|
| Codici diversi | codici come `<mag>`, `%s` o `[pagebreak]` mancanti o cambiati |
| Numeri diversi | un numero presente da una parte sola |
| A capo diversi | un numero di righe diverso |
| Punteggiatura finale diversa | un testo finisce con un segno e l'altro no |
| Spazi | spazi doppi, o diversi all'inizio e alla fine |
| Prima lettera | maiuscola da una parte sola |
| Uguale all'originale | testo rimasto identico, che per i nomi va bene |
| Caratteri che il gioco non può contenere | lettere che impedirebbero di compilare |
| Stesso testo, traduzioni diverse | un originale tradotto in più modi |
| Sviste di scrittura | parole ripetute, accenti o apostrofi sbagliati |
| Diverse dal glossario | l'originale contiene un termine del glossario e la traduzione non lo usa |
| Nomi che non corrispondono | un testo che chiama qualcosa della mod in modo diverso dal suo nome |

Ogni gruppo apre le righe interessate. Spazi, punteggiatura finale e sviste si possono correggere tutti insieme. Sono indicazioni: una differenza può essere voluta.

## Quando una mod si aggiorna

1. Apri la versione nuova della mod.
2. Premi **Importa** e scegli la vecchia traduzione.
3. Le righe con l'originale invariato riprendono la loro traduzione.
4. Il programma elenca i testi cambiati dall'autore, mostra le differenze e tiene la vecchia traduzione fra i suggerimenti.

Se la mod che apri ha già una traduzione, accanto a lei o salvata con ScribeX101, il programma propone di aprirla.

**Confronta** mostra solo le righe diverse da un altro file. Funziona anche fra formati differenti, per esempio un `.eet` e un `.sst`.

## Compilare la mod tradotta

Un file di traduzione contiene solo i testi, quindi per compilare serve anche la **mod originale**. ScribeX101 la trova da solo se la ricorda da quando hai salvato, o se è nella stessa cartella con lo stesso nome; altrimenti sceglila con **File › Collega il plugin originale**.

1. Premi **Compila la mod** (Ctrl+B).
2. Il programma mostra quante righe sono validate, da validare e da tradurre, e avvisa se ci sono codici o numeri diversi.
3. Scegli se scrivere solo le righe validate, o anche quelle dubbie.
4. Scegli una cartella: la finestra si apre in `builds`, dentro la cartella di quella mod. L'originale non si può sovrascrivere.
5. ScribeX101 scrive la mod, **la rilegge e confronta ogni testo**. Se è tutto a posto dice «Fatto»; altrimenti elenca ciò che non lo è.

Cambiano solo i testi. Il resto del plugin viene copiato così com'è, e l'estensione rimane la stessa. Se il testo originale di una riga non coincide con quello del plugin, la riga non viene scritta ed è segnalata.

Per alcune lingue può servire una mod che aggiunga i loro caratteri al gioco.

## Salvare e scambiare traduzioni

| Formato | Serve per | Da sapere |
|---|---|---|
| `.eet` | lavorare in ScribeX101 o EET4 | conserva stati e colori |
| `.sst` | lavorare con xTranslator | non ricorda le righe validate né i testi degli script |
| `.xml` per xTranslator | importare in xTranslator | solo le righe tradotte |
| `.xml` per EET4 | importare in EET4 | solo le righe tradotte; lo legge anche xTranslator, come righe parziali |
| `.csv` | usare un foglio di calcolo | esporta le righe mostrate |

**Ctrl+S** chiede se salvare in `.eet` o in `.sst`. Con la spunta **Salva così per il resto della sessione** non lo chiede più, finché non chiudi il programma. I file MCM, FOMOD, `.yaml` e MagicLoader si salvano sempre in `.eet`.

Al primo salvataggio ScribeX101 crea una cartella per la mod, e da lì in poi propone quella. Puoi sempre scegliere un altro posto, e una traduzione aperta da un'altra cartella si salva ancora dov'era.

```
%APPDATA%\ScribeX101\translations
└─ Nome della mod
   ├─ saves     salvataggi .eet e .sst
   ├─ builds    mod compilate
   └─ exports   file .csv e .xml, creata quando esporti
```

Le esportazioni usano le righe che vedi: puoi filtrare prima ed esportare solo una parte della mod.

Il lavoro non salvato viene **copiato in automatico** ogni 20 secondi circa, più di rado sulle mod molto grandi. Se il programma si chiude all'improvviso, riapri il file e ti propone di ripristinare la copia.

## Claude e ChatGPT

ScribeX101 contiene un server MCP, il collegamento che Claude e ChatGPT usano per lavorare con altri programmi. Agiscono sulle mod aperte nella finestra, e vedi le modifiche mentre avvengono.

**È spento finché non lo permetti.** Apri **Strumenti › Claude e ChatGPT**, metti la spunta al permesso e premi **Collega** accanto al programma che usi:

| Programma | Cosa fa il pulsante |
|---|---|
| Claude per Windows | prepara un'estensione e la apre; confermi tu in Claude |
| Claude Code | aggiunge il server alle tue impostazioni utente |
| ChatGPT per Windows e Codex | aggiunge una sezione a `~/.codex/config.toml`, tenendo una copia del file |
| ChatGPT nel browser | copia i comandi per il tunnel di OpenAI, che richiede un tunnel e una chiave API tuoi |

Se sposti `ScribeX101.exe`, ripeti il collegamento.

Poi puoi chiedere, per esempio:

- «Inizia la traduzione.»
- «Traducimi le prime 100 righe di Lighthouse.»
- «Come si traduce questa parola nel gioco ufficiale?»
- «Controlla la mod e sistema i codici mancanti.»
- «Annulla l'ultima modifica.»

Puoi anche parlare, se la modalità vocale della tua app può usare gli strumenti collegati. Le mod si chiamano per nome, e il programma tiene conto di sigle ed errori di trascrizione. Se le mod possibili sono più d'una, l'assistente chiede quale.

<details>
<summary>I 15 strumenti a disposizione dell'assistente</summary>

| Strumento | Cosa fa |
|---|---|
| `status` | elenca mod aperte, lingue, avanzamento e database |
| `open_mod` | trova e apre una mod dal nome o dal percorso |
| `list_rows` | legge le righe, con filtri e suggerimenti |
| `suggest_translations` | guarda più a fondo poche righe |
| `search_database` | cerca i termini ufficiali |
| `glossary` | legge e cambia il glossario della mod |
| `write_translations` | scrive fino a 200 righe per volta |
| `fill_automatically` | avvia Riempi da solo |
| `check_translations` | avvia i controlli |
| `undo_last` | annulla l'ultima modifica dell'assistente |
| `save_translation` | salva un `.eet` o un `.sst` |
| `build_mod` | compila la mod tradotta |
| `import_translations` | importa da un altro file |
| `export_translations` | esporta in `.csv` o XML |
| `close_mod` | chiude una scheda senza lavoro da salvare |

</details>

**Protezioni**

- Le righe validate, i file esistenti e la riga in cui stai scrivendo non si toccano, a meno che l'assistente dichiari in modo esplicito che hai accettato di sostituire righe validate o file.
- Ogni modifica si annulla con Ctrl+Z.
- L'assistente ha l'istruzione di non validare righe se non glielo chiedi: verde vuol dire che le ha lette una persona.
- La mod originale non viene mai sovrascritta.

## Lingue e aspetto

**Interfaccia, 11 lingue**: inglese, italiano, francese, tedesco, spagnolo, portoghese, polacco, russo, cinese, giapponese e arabo.

**Traduzione, 23 lingue**, in qualunque combinazione: inglese, italiano, francese, tedesco, spagnolo, spagnolo latinoamericano, portoghese brasiliano, polacco, russo, cinese semplificato e tradizionale, giapponese, coreano, arabo, turco, ceco, ungherese, greco, thailandese, svedese, danese, norvegese e finlandese. Il gioco deve essere in grado di mostrare quei caratteri.

In **Vista › Aspetto** scegli:

- sette temi (Chiaro, Scuro, Carta, Notte, Terminale, Prugna, Alto contrasto) o quello di Windows;
- sei colori: sfondo, accento e i quattro stati principali delle righe;
- una tavolozza adatta ai daltonici;
- carattere, grandezza del testo e altezza delle righe;
- se mostrare i nomi sotto le icone, il pannello dei suggerimenti e la colonna Origine.

I colori che renderebbero il testo poco leggibile vengono corretti dal programma.

![La finestra dell'aspetto](docs/img/appearance-it.png)

## Scorciatoie da tastiera

| Tasti | Azione |
|---|---|
| Ctrl+O | apri |
| Ctrl+S / Ctrl+Maiusc+S | salva, scegliendo il formato / salva come `.eet` |
| Ctrl+B | compila la mod |
| Ctrl+Tab / Ctrl+Maiusc+Tab | mod successiva / precedente |
| Ctrl+1 … Ctrl+9 | vai a quella scheda |
| Ctrl+W | chiudi la mod |
| Ctrl+Z / Ctrl+Y | annulla / ripeti |
| Ctrl+F / Ctrl+H | cerca / sostituisci |
| Ctrl+Invio | valida e vai avanti |
| Ctrl+G | prossima riga da tradurre |
| F10 / Maiusc+F10 | valida / togli la validazione |
| Ctrl+Maiusc+F10 | segna come sospetta |
| F8 oppure Ctrl+D | copia l'originale |
| Ctrl+Canc | svuota la traduzione |
| Ctrl+F6 | applica alle righe uguali |
| Ctrl+F10 | aggiungi ai miei termini |
| Ctrl+Maiusc+G | aggiungi al glossario |
| F3 | cerca nei database |
| F5 | riempi le righe scelte |
| F7 | controlla |
| F12 | traduci online le righe scelte |
| Ctrl+I oppure Ctrl+L | importa |
| Ctrl+T | tema chiaro o scuro |
| Ctrl+, | impostazioni |
| F1 | guida rapida |

## Se vieni da EET4 o xTranslator

**Da EET4**

- I tuoi file `.eet` si aprono direttamente, con stati e colori.
- I file della cartella `BDD` si aggiungono da **Database**.
- I database personali diventano **I miei termini**, e i `TradAuto*.xml` si importano nelle **Regole**.
- F3, F5, F8, F10, F12, Ctrl+F6 e Ctrl+F10 fanno quello che ti aspetti.
- **Non ci sono**: correttore ortografico, traduzione di massa con chiavi Google o OpenAI, analisi di cartelle, estrattore generale per BSA/BA2, script PEX, finestra INNR, anteprima dei libri, conversione in mod localizzata, file DSD e matrici di sostituzione.

**Da xTranslator**

- Apri il `.sst`, poi collega la mod per vedere le righe ancora da tradurre. Se nome e cartella coincidono, succede da solo.
- I tuoi dizionari `.sst` si aggiungono in **Database**.
- «Finalize» è **Compila la mod**, e le corrispondenze «heuristic» sono nei **Suggerimenti**.

## I tuoi dati e la privacy

- Impostazioni, regole, glossari, origine delle righe, database, traduzioni salvate e copie automatiche stanno in `%APPDATA%\ScribeX101`.
- I testi escono dal computer solo quando usi **DeepL**, quando li incolli tu in un sito, o quando li fai leggere a **Claude o ChatGPT**. In quei casi arrivano all'azienda che gestisce il servizio.
- All'avvio il programma chiede a GitHub il numero dell'ultima versione. Non manda niente di te o delle tue mod, e puoi spegnerlo in **File › Impostazioni**.
- La chiave DeepL viene conservata cifrata da Windows, per il tuo account utente.
- Togliendo il permesso agli assistenti, il loro accesso si chiude.

## Limiti noti

- Nessuna mod di Oblivion o Morrowind compilata con ScribeX101 è stata provata nel gioco.
- Per Oblivion Remastered, ScribeX101 apre i plugin e i `.json` di MagicLoader, non le tabelle `.locres` del gioco né la sezione `Localization` con più lingue. I testi scritti direttamente in un plugin possono comparire nel gioco con `[NL]` davanti, o con le accentate sbagliate: dipende dal gioco.
- In Morrowind i nomi delle celle, i nomi degli argomenti di dialogo e i testi degli script non si possono tradurre: il gioco li cerca per nome, e cambiarli romperebbe porte, collegamenti e missioni. I testi di scelte e messaggi nei risultati dei dialoghi invece si traducono.
- Morrowind trasforma in collegamenti i nomi degli argomenti che trova nei dialoghi. Se una traduzione non contiene più il nome di un argomento, il programma lo dice dopo la compilazione. Conosce gli argomenti della mod e quelli dei suoi file master, come `Morrowind.esm`, quando sono nella stessa cartella.
- Il motore originale di Morrowind ha posto per 31 caratteri in un nome e 512 in una battuta. I testi più lunghi vengono scritti ed elencati; i gradi di fazione oltre 31 vengono rifiutati. OpenMW non ha questi limiti, quindi nei suoi file la lunghezza non si controlla.
- xTranslator non supporta Oblivion né Morrowind: un `.sst` di questi giochi serve solo in ScribeX101. Per EET4 usa il `.eet`.
- Fallout 76 non è stato provato su un plugin vero: le mod trovate per questo gioco sono archivi `.ba2` che non ne hanno. Il programma avvisa prima di compilare.
- La lettura degli archivi compressi in LZ4 (alcuni `.bsa` di Skyrim Special Edition e `.ba2` di Starfield) è stata controllata solo su archivi di esempio. Quelli non compressi sono stati letti da mod vere dei due giochi.
- In New Vegas, il testo di uno script si può scrivere solo se si trova nello script compilato. Gli altri vengono segnalati.
- Il programma controlla i file che scrive, non come si comportano nel gioco.

Tieni sempre una copia della mod originale, e prova il risultato in gioco prima di condividerlo. Prima di pubblicare una traduzione chiedi il permesso all'autore, se la mod lo richiede.

## Per chi sviluppa

Il programma è scritto in Python 3.14 con PySide6. Per avviarlo dal sorgente, nella cartella del progetto:

```powershell
python -m pip install "PySide6-Essentials==6.12.1"
python run.py
```

| Cartella | Contenuto |
|---|---|
| `scribex101/` | il programma; i testi dell'interfaccia sono in `locales/`, un file per lingua |
| `tools/build.ps1` | crea `dist\ScribeX101.exe` con PyInstaller; GitHub lo esegue a ogni versione |
| `docs/` | immagini |
| `licenses/` | licenze dei componenti usati |

- `python run.py --mcp` avvia il server MCP su standard input e output.
- La variabile `SCRIBEX101_DATA` sposta la cartella dei dati: si lavora sul codice senza toccare i propri.
- Un testo nuovo dell'interfaccia va aggiunto in tutte le 11 lingue.
- Non aggiungere al repository testi di Bethesda, database o mod di altri.

## Link utili

- **Problemi e idee:** scrivili nelle [Issues di GitHub](https://github.com/XSpettro101X/ScribeX101/issues). Serve un account GitHub gratuito. Per un problema, indica il gioco, la versione di ScribeX101 e cosa stavi facendo.
- **Ultima versione:** [pagina delle release](https://github.com/XSpettro101X/ScribeX101/releases/latest).
- **Donazioni:** se ScribeX101 ti è utile, puoi sostenerlo su [Ko-fi](https://ko-fi.com/xspettro101x). Il programma è gratuito: le donazioni sono libere e non sbloccano niente.

Nel programma questi link sono in **Aiuto › Link utili**.

## Licenza e crediti

ScribeX101 è distribuito con la [Mozilla Public License 2.0](LICENSE). Le licenze dei componenti usati sono in [`licenses/`](licenses/README.txt).

Gli elenchi dei campi di testo di Skyrim, Starfield e Fallout 76 si basano sulle definizioni di [xTranslator](https://github.com/MGuffin/xTranslator) (MPL-2.0). Quelli di Oblivion e Morrowind sulle definizioni di [xEdit](https://github.com/TES5Edit/TES5Edit) (MPL-2.0); il formato di Morrowind è stato confrontato anche con [OpenMW](https://openmw.org) e [tes3](https://github.com/Greatness7/tes3).

ScribeX101 è un progetto indipendente. Non è affiliato a Bethesda, EET4, xTranslator, DeepL, Anthropic o OpenAI. Nomi e marchi appartengono ai rispettivi proprietari.
