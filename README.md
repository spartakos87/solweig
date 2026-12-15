# SOLWEIG

## Docker & REST API

**Οδηγίες για το fork `spartakos87/solweig`** · [Εκκίνηση Docker](#εκκίνηση-με-docker-compose) · [Endpoint και JSON ανά πόλη](#city-and-json) · [Μονάδες και ώρα](#units-and-time) · [Πηγές GeoTIFF](#geotiff-sources) · [Εγκατάσταση πολλών πόλεων](#multiple-cities) · [200 Αθήνα + 800 Θεσσαλονίκη](#mixed-city-batches)

### City and JSON

**Για δρόμους:** `POST http://127.0.0.1:8000/v1/roads` με `Content-Type: application/json`. Βάλε το `city` **μία φορά**, δίπλα στο `timestamp`, και όλους τους δρόμους της συγκεκριμένης περιοχής στη λίστα `roads`. Για μεμονωμένα σημεία δες το [παράδειγμα για αισθητήρες](#points-json).

**Ποια πόλη χρησιμοποιεί αν δεν στείλω `city`;**

| Τι έχει διαθέσιμο η υπηρεσία | Αν λείπει το `city` |
| --- | --- |
| Demo (`SOLWEIG_DEMO=1`) | Χρησιμοποιεί μόνο το `athens-demo`, δείγμα 400 × 400 m, όχι όλη την Αθήνα. |
| Μία πραγματική περιοχή, π.χ. μόνο `site-data/thessaloniki/dsm.tif` | Επιλέγει τη μοναδική περιοχή, εδώ τη `thessaloniki`. |
| Δύο ή περισσότερες περιοχές | **HTTP 422**. Δεν επιλέγει την πρώτη, την τελευταία που χρησιμοποίησες ή την πλησιέστερη στις συντεταγμένες. |

**Ποια ονόματα μπορώ να στείλω;** Κάλεσε `GET http://127.0.0.1:8000/v1/cities` χωρίς σώμα. Για την [ενδεικτική εγκατάσταση τριών πόλεων](#multiple-cities) η απάντηση είναι:

```json
{
  "cities": [
    {"city": "athens", "timezone": "Europe/Athens"},
    {"city": "milan", "timezone": "Europe/Rome"},
    {"city": "thessaloniki", "timezone": "Europe/Athens"}
  ]
}
```

Χρησιμοποίησε το ακριβές αναγνωριστικό από το `city`, όχι το `timezone`. Άγνωστο αναγνωριστικό → HTTP 422. Το `default` είναι το όνομα του `site-data/dsm.tif`, όχι αυτόματη επιλογή όταν υπάρχουν πολλές περιοχές.

**Αν έχω πάνω από δύο πόλεις;** Στείλε ένα ξεχωριστό POST **ανά πόλη για την οποία έχεις μετρήσεις** και ανά χρονική στιγμή. Αν έχεις εγκαταστήσει τρεις πόλεις αλλά μετρήσεις μόνο για Θεσσαλονίκη, στείλε μόνο το δεύτερο JSON. Αν έχεις μετρήσεις και για τις τρεις, στείλε τα παρακάτω τρία JSON διαδοχικά στο **ίδιο** endpoint. Μη στείλεις πίνακα πόλεων ή `city` μέσα σε κάθε δρόμο.

#### POST /v1/roads

Οι τιμές είναι ενδεικτικές. Χρειάζεσαι DSM που να καλύπτει τις αντίστοιχες συντεταγμένες. Κάθε ζεύγος είναι `[longitude, latitude]` (WGS84), το `temperature` είναι θερμοκρασία αέρα σε °C και το `humidity` σχετική υγρασία σε %. Το `Z` δηλώνει UTC.

**1. Αθήνα — δύο δρόμοι στο ίδιο αίτημα**

```json
{
  "city": "athens",
  "timestamp": "2026-07-15T11:00:00Z",
  "interval_minutes": 5,
  "global_rad_w_m2": 820,
  "wind_speed_m_s": 2.0,
  "roads": [
    {
      "coordinates": [[23.73865386, 38.00540925], [23.73946642, 38.00432952], [23.74109869, 38.00335072]],
      "temperature": 32.4,
      "humidity": 45
    },
    {
      "coordinates": [[23.73946642, 38.00432952], [23.74001, 38.00422]],
      "temperature": 35.1,
      "humidity": 39
    }
  ]
}
```

**2. Θεσσαλονίκη — νέο αίτημα**

```json
{
  "city": "thessaloniki",
  "timestamp": "2026-07-15T11:00:00Z",
  "interval_minutes": 5,
  "global_rad_w_m2": 760,
  "wind_speed_m_s": 2.5,
  "roads": [
    {
      "coordinates": [[22.943, 40.631], [22.944, 40.6313]],
      "temperature": 30,
      "humidity": 55
    }
  ]
}
```

**3. Μιλάνο — νέο αίτημα**

```json
{
  "city": "milan",
  "timestamp": "2026-07-15T11:00:00Z",
  "interval_minutes": 5,
  "global_rad_w_m2": 710,
  "wind_speed_m_s": 1.8,
  "roads": [
    {
      "coordinates": [[9.187, 45.4642], [9.188, 45.4644]],
      "temperature": 29.5,
      "humidity": 58
    }
  ]
}
```

Αν αποθηκεύσεις ένα από τα παραπάνω σώματα ως `request.json`, στείλε το με:

```bash
curl -sS -X POST http://127.0.0.1:8000/v1/roads \
  -H 'Content-Type: application/json' --data-binary @request.json
```

Η απάντηση είναι GeoJSON με το `city` που χρησιμοποιήθηκε και μία εγγραφή στη λίστα `features` για κάθε δρόμο, με την ίδια σειρά. Για τον πρώτο δρόμο έλεγξε τα πεδία `status`, `tmrt_c` και `utci_c` στο `features[0].properties`. Δεν υπάρχει σταθερό πλήθος δρόμων: μπορείς να στείλεις 200, 800 ή 14.000 εγγραφές. Για ανακατεμένη λίστα δες το [παράδειγμα ομαδοποίησης σε Python](#mixed-city-batches).

#### Points JSON

**Για μεμονωμένα σημεία:** `POST http://127.0.0.1:8000/v1/points` με `Content-Type: application/json`. Ισχύει ο ίδιος κανόνας επιλογής πόλης. Αντί για γραμμές δίνεις `lon`, `lat`, `temperature_c`, `humidity_pct`:

```json
{
  "city": "thessaloniki",
  "timestamp": "2026-07-15T11:00:00Z",
  "interval_minutes": 5,
  "global_rad_w_m2": 760,
  "wind_speed_m_s": 2.5,
  "points": [
    {"lon": 22.943, "lat": 40.631, "temperature_c": 30, "humidity_pct": 55},
    {"lon": 22.944, "lat": 40.6313, "temperature_c": 31, "humidity_pct": 52}
  ]
}
```

### Εκκίνηση με Docker Compose

Το `SOLWEIG_DEMO=1` φορτώνει το ενσωματωμένο δείγμα για δοκιμές χωρίς δικά σου αρχεία. Για πραγματικές πόλεις πήγαινε στις ενότητες [GeoTIFF sources](#geotiff-sources) και [Multiple cities](#multiple-cities) και χρησιμοποίησε `SOLWEIG_DEMO=0`.

Χρειάζεσαι Git και Docker με Compose v2 (π.χ. Docker Desktop σε macOS/Windows). Οι παρακάτω εντολές είναι για Terminal σε Mac ή Linux. Το `pip install solweig` μόνο του **δεν** εγκαθιστά αυτό το API.

```bash
git clone --branch main https://github.com/spartakos87/solweig.git
cd solweig
mkdir -p site-data
SOLWEIG_DEMO=1 docker compose up --build -d
docker compose logs -f api
```

Αν έχεις ήδη το fork, ενημέρωσε το `main` με `git fetch origin`, `git switch main`, `git pull --ff-only origin main` και ξανατρέξε το Compose με `--build`. Αν είχες κατεβάσει **μόνο** το προηγούμενο branch με `--depth 1`, εκτέλεσε πρώτα `git remote set-branches --add origin main`.

Σε PowerShell εκτέλεσε `$env:SOLWEIG_DEMO="1"` και μετά `docker compose up --build -d`. Για επαναφορά σε πραγματικά δεδομένα βάλε `$env:SOLWEIG_DEMO="0"` και `$env:SOLWEIG_GEOMETRY_ONLY="0"` πριν ξανατρέξεις το Compose.

Περίμενε το `Application startup complete`. Η πρώτη εκκίνηση προετοιμάζει σκιάσεις και γεωμετρία. Με Ctrl+C σταματάς την παρακολούθηση των logs, όχι την υπηρεσία.

- **REST API:** <http://127.0.0.1:8000> · **Swagger / Try it out:** <http://127.0.0.1:8000/docs> · [OpenAPI JSON](http://127.0.0.1:8000/openapi.json).
- **Έλεγχος:** `curl -fsS http://127.0.0.1:8000/health`. Στο demo αναμένεις `mode: athens-demo`, `shape: [400, 400]`, `pixel_size_m: 1.0`. Το `/` δεν είναι σελίδα εφαρμογής.
- **Τερματισμός:** `docker compose down`. Ο τόμος προεπεξεργασίας παραμένει. Το Compose εκθέτει την υπηρεσία μόνο τοπικά, χωρίς authentication. Δεν εγκαθιστά δημόσιο server.

### Πρώτο αίτημα με δρόμους στο demo

Το [έτοιμο JSON δρόμων](service/roads-example.json) και το [JSON σημείων](service/example.json) παραλείπουν το `city` επειδή στο demo υπάρχει μόνο το `athens-demo`. Για δικά σου DSM χρησιμοποίησε τα [JSON με ρητή επιλογή πόλης](#city-and-json). Από τον ριζικό φάκελο του repository:

```bash
curl -fsS http://127.0.0.1:8000/v1/roads \
  -H 'Content-Type: application/json' \
  --data-binary @service/roads-example.json -o result.geojson
```

Άνοιξε το `result.geojson` στο QGIS ή διάβασέ το ως JSON. Στο Swagger επίλεξε **POST /v1/roads → Try it out → Execute**. Στο demo μπορείς επίσης να δηλώσεις ρητά `"city": "athens-demo"`, όχι `"city": "athens"`.

Κάθε εγγραφή στο `roads` είναι μία γραμμή με **τουλάχιστον δύο διαφορετικές κορυφές**. Στείλε ζεύγη `[longitude, latitude]` σε WGS84 / EPSG:4326, με τη σειρά που διατρέχουν τη γραμμή. Το `temperature` και το `humidity` αφορούν ολόκληρη τη γραμμή. Δεν χρειάζονται id, όνομα, προκαθορισμένο πλήθος κορυφών ή πρόσθετο flag. Αν θέλεις να ταυτοποιήσεις τις γραμμές, τα `OBJECTID`, `osm_id`, `name` είναι προαιρετικά και επιστρέφονται όταν τα στείλεις.

Για συμβατότητα με εξαγωγές βάσεων γίνονται δεκτά και `Shape` (WKT LINESTRING ή λίστα), `Mean_Summer` και `Mean_humidity`. Μην χρησιμοποιείς τα παλιά ονόματα παράλληλα με τα νέα στην ίδια εγγραφή. Άλλες στήλες όπως `Mean_aqi` αγνοούνται. Στο JSON γράφουμε `null`, όχι `None`.

### Units and time

| Πεδίο | Μονάδες και χρήση |
| --- | --- |
| `timestamp` | Τέλος διαστήματος, ISO 8601 με `Z` (UTC) ή ρητή διαφορά από UTC. Χωρίς ζώνη: HTTP 422. |
| `interval_minutes` | Διάρκεια μέτρησης σε λεπτά, 1–1440, προεπιλογή 1. Η θέση του ήλιου υπολογίζεται στο μέσο του διαστήματος. |
| `global_rad_w_m2` | Ολική ηλιακή ακτινοβολία σε οριζόντιο επίπεδο (GHI), **W/m²**, όχι Wh/m². Απαιτείται για το SOLWEIG. |
| `wind_speed_m_s` | Ταχύτητα ανέμου στα 10 m, **m/s**. Χωρίς άνεμο επιστρέφεται Tmrt αλλά όχι UTCI. |
| `temperature` | Θερμοκρασία **αέρα** σε °C. |
| `humidity` | Σχετική υγρασία σε %, 0–100. Το 55% γράφεται `55`, όχι `0.55`. |
| `length_m`, `tmrt_c`, `utci_c` | Γεωδαιτικό μήκος σε m, μέση θερμοκρασία ακτινοβολίας σε °C, UTCI σε °C. |

**Ώρα:** Το `2026-07-15T11:00:00Z` αντιστοιχεί στο `2026-07-15T14:00:00+03:00` στην Αθήνα και στη Θεσσαλονίκη. Τον χειμώνα, `2026-01-15T11:00:00Z` σημαίνει `2026-01-15T13:00:00+02:00`. Η υπηρεσία μετατρέπει τη χρονική στιγμή στη [ζώνη της επιλεγμένης περιοχής](#multiple-cities) πριν καλέσει το μοντέλο. Στο πρώτο παράδειγμα με διάστημα 5 λεπτών, χρησιμοποιεί θέση ήλιου στις 13:57:30 τοπική ώρα. Στείλε ξεχωριστό αίτημα ανά χρονικό διάστημα.

**Προσοχή στις μετρήσεις:** Αν το `Mean_Summer` είναι δορυφορική θερμοκρασία επιφάνειας (LST) ή θερμοκρασία ασφάλτου, **μην** το δηλώσεις ως θερμοκρασία αέρα. Δώσε πραγματική θερμοκρασία αέρα στο `temperature`. Οι εποχικοί μέσοι όροι αέρα/υγρασίας με καιρό μιας συγκεκριμένης ώρας περιγράφουν υποθετικό σενάριο, όχι παρατήρηση εκείνης της ώρας.

### Μόνο έλεγχος γεωμετρίας, χωρίς DSM

```bash
SOLWEIG_GEOMETRY_ONLY=1 docker compose up --build -d
curl -fsS http://127.0.0.1:8000/v1/roads/geometry \
  -H 'Content-Type: application/json' \
  -d '[{"coordinates":[[23.73865,38.00540],[23.73946,38.00432],[23.74109,38.00335]]}]'
```

Το endpoint δέχεται **απευθείας λίστα** εγγραφών και επιστρέφει GeoJSON με τις αρχικές κορυφές, πλήθος κορυφών και μήκος. Λειτουργεί και με ενεργό μοντέλο. Στο `geometry-only` οι προσομοιώσεις επιστρέφουν 503.

### Πραγματική περιοχή αντί για demo

Το δείγμα `demos/data/athens` καλύπτει **μόνο 400 × 400 m**, όχι ολόκληρη την Αθήνα. Χρησιμοποιεί τα DSM/DEM του [αρχικού παραδείγματος](demos/athens-demo.py), όχι πραγματικές μετρήσεις καιρού. Βάλε τα δικά σου GeoTIFF στον φάκελο `site-data/`:

- `dsm.tif` (υποχρεωτικό): απόλυτα υψόμετρα εδάφους και κτιρίων σε m. Χρειάζεται και περιθώριο γύρω από τους δρόμους για σκιάσεις.
- `dem.tif` (συνιστάται): υψόμετρο γυμνού εδάφους σε m. Προαιρετικά `cdsm.tif`, `tdsm.tif` (σχετικά ύψη βλάστησης σε m), `land_cover.tif` (κλάσεις SOLWEIG).
- Ίδιο προβολικό CRS σε μέτρα, π.χ. ΕΓΣΑ87 / EPSG:2100, τετράγωνα pixel, βορράς επάνω. Το CRS των συντεταγμένων του αιτήματος παραμένει **EPSG:4326**. Το API δεν διαβάζει απευθείας τη βάση σου.

```bash
SOLWEIG_DEMO=0 SOLWEIG_GEOMETRY_ONLY=0 docker compose up --build -d
docker compose logs -f api
```

Έλεγξε ότι το `/health` δείχνει `mode: site`. Η υπηρεσία προετοιμάζει μία περιοχή στη μνήμη. Το `SOLWEIG_MAX_CELLS` έχει προεπιλογή 1.000.000 κελιά ανά αρχείο, **όχι** ανά αριθμό δρόμων. Για μεγαλύτερες περιοχές χώρισε τα raster με περιθώριο ή αύξησε το όριο μόνο αν επαρκεί η RAM. Δεν γίνεται αυτόματη συνένωση διαφορετικών DSM.

### GeoTIFF sources

**Πού θα βρω τα TIFF;** Η εφαρμογή δεν τα κατεβάζει αυτόματα. Πρώτα βρες το περίγραμμα των δρόμων της πόλης (το `/v1/roads/geometry` επιστρέφει GeoJSON που ανοίγει στο QGIS). Αναζήτησε στοιχεία που καλύπτουν τους δρόμους **και** τα κοντινά κτίρια, όχι μόνο τα κελιά του οδικού δικτύου.

1. **Ελλάδα:** Άνοιξε τη [Γεωπύλη INSPIRE του Ελληνικού Κτηματολογίου μέσω gov.gr](https://www.gov.gr/el/services/1001183/geopule-geokhorikon-dedomenon-inspire-ellenikou-ktematologiou). Έλεγξε τη διαθεσιμότητα μοντέλων εδάφους για την περιοχή και ακολούθησε τη διαδικασία αίτησης στο Κτηματολόγιο. Ζήτησε ρητά και μοντέλο επιφάνειας **με κτίρια** από τον αρμόδιο φορέα ή την υπηρεσία GIS του δήμου. Δεν είναι δεδομένο ότι διατίθεται ανοιχτό ζεύγος DSM/DTM για κάθε ελληνική πόλη.
2. **Άλλες χώρες:** Στο [OpenTopography](https://portal.opentopography.org/datasets) αναζήτησε πόλη ή όρια σε lon/lat. Επίλεξε Airborne Lidar, έλεγξε την κάλυψη, τις ημερομηνίες και την άδεια. Κατέβασε raster DSM και DTM όπου προσφέρονται. Αρχεία LAS/LAZ είναι νέφη σημείων και δεν μετονομάζονται σε TIFF. Για την Αγγλία, παράδειγμα πηγής είναι η [Environment Agency — DSM 1 m](https://dsp.environment.data.gov.uk/dataset/9ba4d5ac-d596-445a-9056-dae3ddec0178) και το αντίστοιχο προϊόν DTM. Ένα ακατέργαστο DSM μπορεί να περιλαμβάνει δέντρα· διαχώρισέ τα αν θα χρησιμοποιήσεις χωριστό CDSM.
3. **Ευρωπαϊκές πόλεις χωρίς κατάλληλο DSM:** Τα [Urban Atlas Building Block Height 2021](https://land.copernicus.eu/en/products/urban-atlas/building-height-2021) και [2012](https://land.copernicus.eu/en/products/urban-atlas/building-height-2012?tab=download) παρέχουν ύψη οικοδομικών τετραγώνων σε πλέγμα 10 m για επιλεγμένες περιοχές. Έλεγξε το Download και τον οδηγό του προϊόντος. Είναι **σχετικά ύψη**, όχι έτοιμο `dsm.tif`. Για προσεγγιστική μελέτη μπορείς να προσθέσεις σωστά ευθυγραμμισμένα ύψη κτιρίων σε πραγματικό DTM, εφόσον επιβεβαιώσεις τις μονάδες και τους κωδικούς NoData. Το [Copernicus GLO-30](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM) είναι DSM 30 m, όχι γυμνό έδαφος. Μην προσθέτεις ύψη κτιρίων πάνω του. Η αναδειγματοληψία σε 1 m δεν αποκαθιστά δρόμους και στενά που δεν διακρίνονται στην πηγή.

**Προετοιμασία στο QGIS:** Πρόσθεσε τα raster, έλεγξε CRS, υψόμετρα, κατακόρυφο σύστημα αναφοράς και NoData. Αν είναι σε πλακίδια, κάνε Build Virtual Raster ανά είδος. Με Warp (Reproject) και Align Rasters όρισε τοπικό προβολικό CRS σε μέτρα, κοινή ανάλυση, όρια, αρχή πλέγματος και τετράγωνα pixel. Κάνε περικοπή στην περιοχή ενδιαφέροντος με περιθώριο και αποθήκευσε μονοκάναλα GeoTIFF. Μην χρησιμοποιείς ορθοφωτογραφία RGB ή χάρτη χρωμάτων αντί για αριθμητικές τιμές υψομέτρου.

Παράδειγμα με [GDAL](https://gdal.org/en/stable/programs/gdalwarp.html) εκτός container για πηγές 1 m που **ήδη καλύπτουν** την περιοχή του παραδείγματος Κηφισίας. Αντικατάστησε τα ονόματα εισόδου και, για άλλη περιοχή, τα όρια `xmin ymin xmax ymax`, το CRS και την ανάλυση. Τα όρια είναι σε μέτρα ΕΓΣΑ87, όχι μοίρες. Οι εντολές δεν κατεβάζουν δεδομένα.

```bash
mkdir -p site-data/athens
gdalwarp -t_srs EPSG:2100 -te 478600 4203800 479300 4204500 -tr 1 1 -tap -r near -ot Float32 -dstnodata -9999 -of GTiff source_dsm.tif site-data/athens/dsm.tif
gdalwarp -t_srs EPSG:2100 -te 478600 4203800 479300 4204500 -tr 1 1 -tap -r bilinear -ot Float32 -dstnodata -9999 -of GTiff source_dtm.tif site-data/athens/dem.tif
gdalinfo site-data/athens/dsm.tif
gdalinfo site-data/athens/dem.tif
```

Για φάκελο πλακιδίων χρησιμοποίησε πρώτα [gdalbuildvrt](https://gdal.org/en/stable/programs/gdalbuildvrt.html), π.χ. `gdalbuildvrt -vrtnodata -9999 surface.vrt tiles/dsm/*.tif`, και δώσε το VRT ως είσοδο. Βεβαιώσου ότι οι πηγές έχουν σωστό NoData. Έλεγξε οπτικά με τους δρόμους πάνω από τα raster.

### Multiple cities

Ένας φάκελος ανά πόλη ή περιοχή. Ενδεικτική δομή (τα πραγματικά αρχεία δεν περιλαμβάνονται):

```text
site-data/
  athens/
    dsm.tif
    dem.tif
    timezone.txt
  thessaloniki/
    dsm.tif
    dem.tif
  milan/
    dsm.tif
    dem.tif
    timezone.txt
```

Το όνομα φακέλου είναι το αναγνωριστικό `city`: πεζά λατινικά, αριθμοί, παύλα ή κάτω παύλα, αρχίζοντας με γράμμα ή αριθμό. Τα `default` και `athens-demo` είναι δεσμευμένα. Το προαιρετικό `timezone.txt` περιέχει μία ζώνη IANA, π.χ. `Europe/Rome` για Μιλάνο. Αν λείπει, ισχύει το `SOLWEIG_TIMEZONE` (προεπιλογή `Europe/Athens`). Υποστηρίζεται και η παλιότερη διάταξη `site-data/dsm.tif` με id `default`.

```bash
SOLWEIG_DEMO=0 SOLWEIG_GEOMETRY_ONLY=0 docker compose up --build -d --force-recreate
curl -fsS http://127.0.0.1:8000/v1/cities
```

- Για `/v1/roads`, `/v1/points` και `/v1/map` βάλε το `city` στο [σώμα του αιτήματος](#city-and-json). Στο `/v1/weather` χρησιμοποίησε `?city=athens`. Η γεωμετρία χωρίς προσομοίωση δεν χρειάζεται πόλη.
- Οι φάκελοι ανιχνεύονται κατά την εκκίνηση. Αλλάζεις πόλη με το επόμενο request χωρίς restart. Μετά από προσθήκη ή αλλαγή αρχείων, κάνε επανεκκίνηση. Η υπηρεσία κρατά στη RAM ένα μοντέλο και στον δίσκο ξεχωριστή cache ανά πόλη. Η πρώτη χρήση κάθε περιοχής μπορεί να καθυστερήσει.
- Σε λειτουργία demo είναι διαθέσιμο **μόνο** το `athens-demo`. Τα πραγματικά TIFF και το demo δεν συνδυάζονται.

### Mixed city batches

**Έχω 1.000 εγγραφές, 200 από Αθήνα και 800 από Θεσσαλονίκη. Τι στέλνω;** Δύο διαδοχικά HTTP αιτήματα στο ίδιο endpoint, όχι ένα ανά εγγραφή. Η σειρά των εγγραφών στη βάση δεν έχει σημασία. Πρώτα έλεγξε στο `GET /v1/cities` ότι υπάρχουν και οι δύο περιοχές. Με πολλές περιοχές το `/health` μπορεί να δείχνει `city: null` μέχρι την πρώτη προσομοίωση.

| Αίτημα | Πεδίο δίπλα στο `timestamp` | Περιεχόμενο του `points` ή του `roads` | Αρχείο επιφάνειας |
| --- | --- | --- | --- |
| 1 | `"city": "athens"` | Οι 200 εγγραφές της Αθήνας | `site-data/athens/dsm.tif` |
| 2 | `"city": "thessaloniki"` | Οι 800 εγγραφές της Θεσσαλονίκης | `site-data/thessaloniki/dsm.tif` |

Το API **δεν αναγνωρίζει αυτόματα την πόλη από τις συντεταγμένες**. Αν δεν υπάρχει πεδίο πόλης στη βάση, αντιστοίχισε πρώτα κάθε εγγραφή στην περιοχή που καλύπτει το αντίστοιχο DSM, π.χ. με χωρική σύνδεση (spatial join) στο GIS. Έλεγξε χωριστά τις εγγραφές εκτός κάλυψης ή σε επικαλυπτόμενες περιοχές. Μη χωρίζεις τη λίστα με βάση τη θέση της εγγραφής.

- Χωρίς `city` όταν υπάρχουν πολλά DSM ή με άγνωστο `city`: HTTP 422.
- Αν στείλεις και τις 1.000 εγγραφές με `"city": "athens"` στο `/v1/points`, ένα μόνο σημείο εκτός DSM ή σε κελί NoData απορρίπτει **όλο** το αίτημα με 422.
- Στο `/v1/roads` οι δρόμοι εντελώς εκτός του επιλεγμένου DSM επιστρέφουν `properties.status: "outside_dsm"` και `null` σε Tmrt/UTCI. Για μερική κάλυψη έλεγξε και το `tmrt_fraction`. Δεν γίνεται αναζήτηση σε άλλο DSM.

**Παράδειγμα Python 3.10+ χωρίς επιπλέον πακέτα.** Η παρακάτω συνάρτηση δέχεται μία ανακατεμένη λίστα, ομαδοποιεί **στον client**, στέλνει ένα αίτημα ανά περιοχή και επαναφέρει τα αποτελέσματα στην αρχική σειρά. Το `city` κάθε εγγραφής χρησιμοποιείται μόνο για την ομαδοποίηση. Οι τιμές καιρού είναι ενδεικτικές· άλλαξέ τες ανά περιοχή και χρονικό διάστημα. Χρειάζεσαι δικά σου DSM που να καλύπτουν τις συντεταγμένες, όχι `SOLWEIG_DEMO=1`.

```python
import json
from collections import defaultdict
from urllib.request import Request, urlopen

weather = {
    "athens": {"global_rad_w_m2": 820, "wind_speed_m_s": 2.0},
    "thessaloniki": {"global_rad_w_m2": 760, "wind_speed_m_s": 2.5},
}

def send_by_city(rows, kind="points"):
    result_key = {"points": "points", "roads": "features"}[kind]
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        item = row.copy()
        city = item.pop("city")
        if city not in weather:
            raise ValueError(f"Missing weather for {city}")
        groups[city].append((i, item))

    ordered = [None] * len(rows)
    for city, group in groups.items():
        payload = {
            "city": city,
            "timestamp": "2026-07-15T11:00:00Z",
            "interval_minutes": 5,
            **weather[city],
            kind: [item for _, item in group],
        }
        req = Request(f"http://127.0.0.1:8000/v1/{kind}",
                      data=json.dumps(payload, allow_nan=False).encode(),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=600) as response:
            results = json.load(response)[result_key]
        for (i, _), result in zip(group, results, strict=True):
            ordered[i] = result
    return ordered

points = [
    {"city": "athens", "lon": 23.73865386, "lat": 38.00540925, "temperature_c": 32.4, "humidity_pct": 45},
    {"city": "thessaloniki", "lon": 22.943, "lat": 40.631, "temperature_c": 30, "humidity_pct": 55},
]
for p in send_by_city(points):
    print(p["status"], p["tmrt_c"], p["utci_c"])
```

Για **δρόμους** κράτησε την ίδια συνάρτηση και χρησιμοποίησε `coordinates`, `temperature`, `humidity`. Κάθε γραμμή είναι μία εγγραφή, ανεξάρτητα από το πλήθος των κορυφών της:

```python
roads = [
    {"city": "athens", "coordinates": [[23.73865386, 38.00540925], [23.73946642, 38.00432952]],
     "temperature": 32.4, "humidity": 45},
    {"city": "thessaloniki", "coordinates": [[22.943, 40.631], [22.944, 40.6313]],
     "temperature": 30, "humidity": 55},
]
geojson = {"type": "FeatureCollection", "features": send_by_city(roads, kind="roads")}
with open("roads.geojson", "w", encoding="utf-8") as f:
    json.dump(geojson, f, ensure_ascii=False)
```

Αντικατάστησε τις δύο ενδεικτικές εγγραφές με τη λίστα σου. Τα 200/800 δεν είναι όρια. **Δύο HTTP αιτήματα δεν σημαίνουν απαραίτητα δύο εκτελέσεις του SOLWEIG.** Το πεδίο `runs` μετρά τις εκτελέσεις ανά απόκριση. Για πολλές διαφορετικές μετρήσεις προσάρμοσε το timeout και το μέγεθος παρτίδας.

### Ερμηνεία αποτελεσμάτων και μεγάλες λίστες

Το `POST /v1/roads` επιστρέφει GeoJSON FeatureCollection στην αρχική σειρά. Το μοντέλο υπολογίζει τιμές στα κελιά που διασχίζει η γραμμή. Για κάθε τμήμα του δρόμου, οι μέσοι όροι Tmrt/UTCI σταθμίζονται με το μήκος μέσα στο κάθε κελί. Υπολογίζεται πρώτα το UTCI ανά κελί και έπειτα ο μέσος όρος. Η γραμμή είναι άξονας δρόμου, όχι πολυγωνική επιφάνεια ή ξεχωριστά πεζοδρόμια.

- `coverage_fraction`, `tmrt_fraction`, `utci_fraction`: ποσοστά κάλυψης του μήκους ως κλάσματα 0–1. `partial` σημαίνει ότι ο μέσος αφορά μόνο το διαθέσιμο τμήμα. `outside_dsm` ή `nodata` σημαίνουν ότι δεν υπάρχει έγκυρο αποτέλεσμα. Οι τιμές που λείπουν είναι `null`.
- **Προεπιλογή:** μία ανεξάρτητη εκτέλεση ολόκληρου του raster ανά διαφορετικό ζεύγος θερμοκρασίας/υγρασίας με κάλυψη. Δεν μεταφέρεται θερμική κατάσταση μεταξύ γραμμών ή αιτημάτων. Με 14.000 διαφορετικά ζεύγη μπορεί να χρειαστούν 14.000 εκτελέσεις.
- **Προαιρετική προσέγγιση για μεγάλες λίστες:** πρόσθεσε στο ίδιο επίπεδο με το `roads` το `"reference_weather": {"temperature_c": 32, "humidity_pct": 45}`. Έτσι γίνεται μία εκτέλεση Tmrt με κοινές συνθήκες αναφοράς. Οι τοπικές τιμές επηρεάζουν **μόνο το UTCI**, όχι το Tmrt. Έλεγξε `tmrt_method` και `runs` στην απόκριση.
- Χωρίς περιορισμό εγγραφών από προεπιλογή (`SOLWEIG_MAX_POINTS=0`). Θετική τιμή θέτει όριο ανά αίτημα. Ισχύουν η διαθέσιμη μνήμη και τα χρονικά όρια του client. Για πολλές διαφορετικές τιμές χώρισε τη λίστα δρόμων σε παρτίδες. Ο server εκτελεί μία προσομοίωση κάθε φορά: σε 503 με `Retry-After` περίμενε και ξαναδοκίμασε. Σε 422 έλεγξε το `detail`.
- Το `SOLWEIG_TIMEZONE` ορίζει τη ζώνη της περιοχής. Το `RAYON_NUM_THREADS` ορίζει τα νήματα CPU (Compose: 4). Η εικόνα χρησιμοποιεί την Python του fork και το μεταγλωττισμένο Rust extension της αντίστοιχης έκδοσης στο PyPI. Δεν αναμεταγλωττίζει τοπικές αλλαγές της Rust.

### Άλλα endpoints και tests

| Endpoint | Σώμα / αποτέλεσμα |
| --- | --- |
| `POST /v1/points` | [JSON](service/example.json) με `points` αντί για `roads`. Επιστρέφει Tmrt/UTCI ανά σημείο. |
| `POST /v1/weather` | Μόνο η λίστα σημείων: `[{"lat":38.00540925,"lon":23.73865386,"temperature_c":32.4,"humidity_pct":45}]`. GeoTIFF θερμοκρασίας/υγρασίας, χωρίς SOLWEIG. |
| `POST /v1/map` | Ίδιο σώμα με `/v1/points`. GeoTIFF με 4 ζώνες: Ta, RH, Tmrt, UTCI. |

Τα δύο GeoTIFF χρησιμοποιούν τον πλησιέστερο αισθητήρα ανά κελί και χρειάζονται διαφορετικά pixel εισόδου. Δεν αποτελούν ενιαία φυσική προσομοίωση χωρικά μεταβαλλόμενου καιρού.

Για ελέγχους μέσα στην εικόνα: `docker build --target test -t solweig-api-test .`. Οι [δοκιμές του API](service/test_api.py) χρησιμοποιούν το μικρό δείγμα της Αθήνας και συνθετικά raster, όχι πλήρη δεδομένα των δύο πόλεων. Οι παρακάτω αρχικές οδηγίες αφορούν τη βιβλιοθήκη SOLWEIG και όχι την εκκίνηση της υπηρεσίας του fork.

---

**Map how hot it _feels_ across a city — pixel by pixel.**

SOLWEIG computes **Mean Radiant Temperature (Tmrt)** and thermal comfort indices (**UTCI**, **PET**) for urban environments. Give it a building height model and weather data, and it produces high-resolution maps showing where people experience heat stress — and where trees, shade, and cool surfaces make a difference.

Adapted from the [UMEP](https://github.com/UMEP-dev/UMEP-processing) (Urban Multi-scale Environmental Predictor) platform by Fredrik Lindberg, Sue Grimmond, and contributors — see Lindberg et al. ([2008](https://doi.org/10.1007/s00484-008-0162-7), [2018](https://doi.org/10.1016/j.envsoft.2017.09.020)). Re-implemented in Rust for speed, with optional GPU acceleration.

![UTCI thermal comfort map](docs/UTCI.jpg)
_DSM/DEM data: [PNOA-LiDAR](https://pnoa.ign.es/pnoa-lidar), Instituto Geográfico Nacional (IGN), Spain. CC BY 4.0._

> **Experimental:** This package is an experimental, compatibility-focused implementation of the SOLWEIG model, not the reference implementation. The science is taken from [UMEP](https://github.com/UMEP-dev/umep-solweig), where it continues to be developed, and parity tests pin this package against the reference Python. The API is stabilising but may change. Feedback and bug reports welcome — [open an issue](https://github.com/UMEP-dev/solweig/issues).

**[Documentation](https://umep-dev.github.io/solweig/)** · [Installation](https://umep-dev.github.io/solweig/getting-started/installation/) · [Quick Start](https://umep-dev.github.io/solweig/getting-started/quick-start/) · [API Reference](https://umep-dev.github.io/solweig/api/)

---

## What can you do with it?

- **Urban planning** — Compare street canyon designs, tree planting scenarios, or cool-roof strategies by mapping thermal comfort before and after.
- **Heat risk assessment** — Identify the hottest spots in a neighbourhood during a heatwave, hour by hour.
- **Research** — Run controlled microclimate experiments at 1 m resolution with full radiation budgets.
- **Climate services** — Generate thermal comfort maps for public health warnings or outdoor event planning.

## How it works

SOLWEIG models the complete radiation budget experienced by a person standing in an urban environment:

1. **Shadows** — Which pixels are shaded by buildings and trees at a given sun angle?
2. **Sky View Factor (SVF)** — How much sky can a person see from each point? (More sky = more incoming longwave and diffuse radiation.)
3. **Surface temperatures** — How hot are the ground and surrounding walls, accounting for thermal inertia across the diurnal cycle?
4. **Radiation balance** — Sum shortwave (sun) and longwave (heat) radiation from all directions, using either isotropic or Perez anisotropic sky models.
5. **Tmrt** — Convert total absorbed radiation into Mean Radiant Temperature.
6. **Thermal comfort** — Optionally derive UTCI or PET, which combine Tmrt with air temperature, humidity, and wind.

The computation pipeline is implemented in Rust and exposed to Python via PyO3. Shadow casting and anisotropic sky calculations can optionally run on the GPU via WebGPU. Large rasters are automatically tiled to fit GPU memory constraints.

---

## Install

```bash
pip install solweig
```

**Requirements:** Python 3.11–3.13. Pre-built wheels are available for Linux, macOS, and Windows.

### From source

```bash
git clone https://github.com/UMEP-dev/solweig.git
cd solweig
pip install maturin
maturin develop --release
```

This compiles the Rust extension locally. A Rust toolchain is required.

---

## Quick start

### Minimal example (numpy arrays)

```python
import numpy as np
import solweig
from datetime import datetime

# A flat surface with one 15 m building
dsm = np.full((200, 200), 2.0, dtype=np.float32)
dsm[80:120, 80:120] = 15.0

surface = solweig.SurfaceData.prepare(dsm=dsm, pixel_size=1.0)

location = solweig.Location(latitude=48.8, longitude=2.3, utc_offset=1)  # Paris
weather = solweig.Weather(
    datetime=datetime(2025, 7, 15, 14, 0),
    ta=32.0,          # Air temperature (°C)
    rh=40.0,          # Relative humidity (%)
    global_rad=850.0, # Solar radiation (W/m²)
)

summary = solweig.calculate(surface, weather=[weather], location=location, output_dir="output/")

print(f"Mean Tmrt: {summary.tmrt_mean.mean():.0f}°C")
print(f"Max UTCI:  {np.nanmax(summary.utci_max):.0f}°C")
```

### Real-world workflow (GeoTIFFs + EPW weather)

```python
import solweig

# 1. Load surface — prepare() computes and caches walls/SVF when missing
surface = solweig.SurfaceData.prepare(
    dsm="data/dsm.tif",
    cdsm="data/trees.tif",       # Optional: vegetation canopy heights
    working_dir="cache/",        # Expensive preprocessing cached here
)

# 2. Load weather from an EPW file (standard format from climate databases)
weather_list = solweig.Weather.from_epw(
    "data/weather.epw",
    start="2025-07-01",
    end="2025-07-03",
)
location = solweig.Location.from_epw("data/weather.epw")

# 3. Run — outputs saved as GeoTIFFs, thermal state carried between timesteps
summary = solweig.calculate(
    surface=surface,
    weather=weather_list,
    location=location,
    output_dir="output/",
    outputs=["tmrt", "shadow"],
)

# 4. Inspect results
print(summary.report())
summary.plot()
```

---

## API overview

### Core classes

| Class               | Purpose                                                                                                                                                                       |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SurfaceData`       | Holds all spatial inputs (DSM, CDSM, DEM, land cover) and precomputed arrays (walls, SVF). Use `.prepare()` to load GeoTIFFs with automatic caching.                          |
| `Location`          | Geographic coordinates (latitude, longitude, UTC offset). Create from coordinates, DSM CRS, or an EPW file.                                                                   |
| `Weather`           | Per-timestep meteorological data (air temperature, relative humidity, global radiation, optional wind speed). Load from EPW files or create manually.                         |
| `TimeseriesSummary` | What `calculate()` returns: aggregated mean/max/min grids, sun hours, UTCI threshold exceedance, and per-timestep scalars across the run.                                     |
| `SolweigResult`     | Per-timestep internal result (Tmrt, shadow, UTCI, PET, radiation components) — used for advanced single-step workflows; most users see `TimeseriesSummary` instead.            |
| `HumanParams`       | Body parameters: posture (standing/sitting), absorption coefficients, PET body parameters (age, weight, height, etc.).                                                        |
| `ModelConfig`       | Runtime settings: anisotropic sky, max shadow distance, tile size, ground-scheme flags.                                                                                       |
| `Settings`          | Resolved configuration `calculate()` works from internally; merges `ModelConfig`, kwargs, and JSON defaults. Most users don't construct it directly — see the Settings guide. |
| `ThermalState`      | Internal carry-forward thermal state used across timesteps inside `calculate()`. Surfaced for advanced callers reading `SolweigResult.state` in single-step / chained workflows.|

### Main functions

```python
# Single timestep
summary = solweig.calculate(surface, weather=[weather], output_dir="output/")

# Multi-timestep with thermal inertia (auto-tiles large rasters)
summary = solweig.calculate(surface, weather=weather_list, output_dir="output/")

# Include UTCI and/or PET in per-timestep GeoTIFFs
summary = solweig.calculate(
    surface, weather=weather_list,
    output_dir="output/",
    outputs=["tmrt", "utci", "shadow"],
)

# Input validation
warnings = solweig.validate_inputs(surface, location, weather)
```

### GPU control + observability

```python
# GPU is on by default when available. Toggle all three GPU paths
# (shadows, anisotropic sky, GVF) in a single call.
solweig.disable_gpu()              # force CPU-only (e.g. for benchmarks)
solweig.enable_gpu()               # re-enable

solweig.is_gpu_available()         # True if a GPU device initialised
solweig.get_compute_backend()      # "gpu" or "cpu"

# Counters incremented at every Rust GPU dispatch / fallback site —
# pair `reset` → calculation → check, to prove the GPU path actually ran.
solweig.reset_gpu_metrics()
# ... solweig.calculate(...) ...
assert solweig.gpu_dispatch_count() > 0
assert solweig.gpu_fallback_count() == 0
```

### Convenience I/O

```python
# Load/save GeoTIFFs
data, transform, crs, nodata = solweig.io.load_raster("dsm.tif")
solweig.io.save_raster("output.tif", data, transform, crs)

# Rasterise vector data (e.g., tree polygons → height grid)
raster, transform = solweig.io.rasterise_gdf(gdf, "geometry", "height", bbox=bbox, pixel_size=1.0)

# Download EPW weather data (no API key needed)
epw_path = solweig.download_epw(latitude=37.98, longitude=23.73, output_path="athens.epw")
```

---

## Inputs and outputs

### What you need

| Input          | Required? | What it is                                                                                                |
| -------------- | --------- | --------------------------------------------------------------------------------------------------------- |
| **DSM**        | Yes       | Digital Surface Model — a height grid (metres) including buildings. GeoTIFF or numpy array.               |
| **Location**   | Yes       | Latitude, longitude, and UTC offset. Can be extracted from the DSM's CRS or an EPW file.                  |
| **Weather**    | Yes       | Air temperature, relative humidity, and global solar radiation. Load from an EPW file or create manually. |
| **CDSM**       | No        | Canopy heights (trees). Adds vegetation shading.                                                          |
| **DEM**        | No        | Ground elevation. Separates terrain from buildings.                                                       |
| **Land cover** | No        | Surface type grid (paved, grass, water, etc.). Affects surface temperatures.                              |

### What you get

| Output      | Unit | Description                                                                               |
| ----------- | ---- | ----------------------------------------------------------------------------------------- |
| **Tmrt**    | °C   | Mean Radiant Temperature — how much radiation a person absorbs.                           |
| **Shadow**  | 0–1  | Shadow fraction (1 = sunlit, 0 = fully shaded).                                           |
| **UTCI**    | °C   | Universal Thermal Climate Index — "feels like" temperature.                               |
| **PET**     | °C   | Physiological Equivalent Temperature — similar to UTCI with customisable body parameters. |
| Kdown / Kup | W/m² | Shortwave radiation (down and reflected up).                                              |
| Ldown / Lup | W/m² | Longwave radiation (thermal, down and emitted up).                                        |

### Timeseries summary grids

When running `calculate()` with a list of weather timesteps, the returned `TimeseriesSummary` provides aggregated grids across all timesteps:

| Grid                                | Description                                                 |
| ----------------------------------- | ----------------------------------------------------------- |
| `tmrt_mean`, `tmrt_max`, `tmrt_min` | Overall Tmrt statistics                                     |
| `tmrt_day_mean`, `tmrt_night_mean`  | Day/night Tmrt averages                                     |
| `utci_mean`, `utci_max`, `utci_min` | Overall UTCI statistics                                     |
| `utci_day_mean`, `utci_night_mean`  | Day/night UTCI averages                                     |
| `sun_hours`, `shade_hours`          | Hours of direct sun / shade per pixel                       |
| `utci_hours_above`                  | Dict of threshold → grid of hours exceeding that UTCI value |

Plus a `Timeseries` object with per-timestep spatial means (Tmrt, UTCI, sun fraction, air temperature, radiation, etc.) for plotting.

### Don't have an EPW file? Download one

```python
epw_path = solweig.download_epw(latitude=37.98, longitude=23.73, output_path="athens.epw")
weather_list = solweig.Weather.from_epw(epw_path)
```

---

## Configuration

### Human body parameters

```python
human = solweig.HumanParams(
    posture="standing",  # or "sitting"
    abs_k=0.7,           # Shortwave absorption coefficient
    abs_l=0.97,          # Longwave absorption coefficient
    # PET-specific:
    age=35, weight=75, height=1.75, sex=1, activity=80, clothing=0.9,
)
summary = solweig.calculate(surface, weather=[weather], location=location, human=human, output_dir="output/")
```

### Model options

Key parameters accepted by `calculate()`:

| Parameter               | Default      | Description                                                                                                        |
| ----------------------- | ------------ | ------------------------------------------------------------------------------------------------------------------ |
| `use_anisotropic_sky`   | `True`       | Use Perez anisotropic sky model for more accurate diffuse radiation.                                               |
| `conifer`               | `False`      | Treat trees as evergreen (skip seasonal leaf-off).                                                                 |
| `max_shadow_distance_m` | `1000`       | Maximum shadow reach in metres. Increase for mountainous terrain.                                                  |
| `use_ground_scheme` / `use_outgoing_longwave` | `False` | Opt into the experimental UMEP 2026a ground scheme (force-restore surface temperature + solid-angle outgoing longwave). Requires land cover; both flags together. See the [ground scheme tutorial](https://umep-dev.github.io/solweig/tutorials/05-ground-scheme-experimental/) and [VALIDATION.md](VALIDATION.md) before use. |
| `output_dir`            | _(required)_ | Working directory for all output (summary grids, per-timestep GeoTIFFs, metadata).                                 |
| `outputs`               | `None`       | Which per-timestep grids to save: `"tmrt"`, `"utci"`, `"pet"`, `"shadow"`, `"kdown"`, `"kup"`, `"ldown"`, `"lup"`. |

### Physics and materials

```python
# Custom vegetation transmissivity, posture geometry, etc.
physics = solweig.load_physics("custom_physics.json")

# Custom surface materials (albedo, emissivity per land cover class)
materials = solweig.load_materials("site_materials.json")

summary = solweig.calculate(
    surface=surface,
    weather=weather_list,
    location=location,
    physics=physics,
    materials=materials,
    output_dir="output/",
)
```

---

## GPU acceleration

SOLWEIG uses WebGPU (via wgpu/Rust) for shadow casting and anisotropic sky computations. GPU is enabled by default when available.

```python
import solweig

# Check GPU status
print(solweig.is_gpu_available())     # True/False
print(solweig.get_compute_backend())  # "gpu" or "cpu"
print(solweig.get_gpu_limits())       # {"max_buffer_size": ..., "backend": "Metal"}

# Disable GPU (fall back to CPU)
solweig.disable_gpu()
```

Large rasters are automatically tiled to fit within GPU buffer limits. The tile size is auto-calculated from available resources, or configurable via `ModelConfig`/`tile_size`.

---

## Run metadata and reproducibility

Every timeseries run records a `run_metadata.json` in the output directory capturing the full parameter set:

```python
metadata = solweig.load_run_metadata("output/run_metadata.json")
print(metadata["solweig_version"])
print(metadata["location"])
print(metadata["parameters"]["use_anisotropic_sky"])
print(metadata["timeseries"]["start"], "to", metadata["timeseries"]["end"])
```

---

## QGIS plugin

SOLWEIG is also available as a **QGIS Processing plugin** for point-and-click spatial analysis — no Python scripting required.

### Installation

1. **Plugins** → **Manage and Install Plugins**
2. **Settings** tab → Check **"Show also experimental plugins"**
3. Search for **"SOLWEIG"** → **Install Plugin**

The plugin requires QGIS 4.0+ (Qt6, Python 3.11+). On first use it will offer to install the `solweig` Python library automatically.

### Processing algorithms

Once installed, SOLWEIG algorithms appear in the **Processing Toolbox** under the SOLWEIG group:

| Algorithm                           | Description                                                                                        |
| ----------------------------------- | -------------------------------------------------------------------------------------------------- |
| **Download / Preview Weather File** | Download a TMY EPW file from PVGIS, or preview an existing EPW file.                               |
| **Prepare Surface Data**            | Align rasters, compute wall heights, wall aspects, and SVF. Results are cached and reused.         |
| **Recompute Sky View Factor**       | Advanced: re-run the SVF stage alone on a prepared surface (e.g. after changing vegetation).       |
| **SOLWEIG Calculation**             | Single-timestep or timeseries Tmrt with optional inline UTCI/PET. Supports EPW and UMEP met files. |

### QGIS-specific features

- All inputs and outputs are standard QGIS raster layers (GeoTIFF)
- Automatic tiling for large rasters with GPU support
- QGIS progress bar integration with cancellation support
- Configurable vegetation parameters (transmissivity, seasonal leaf dates, conifer/deciduous)
- Configurable land cover materials table
- UTCI heat stress thresholds for day and night
- Run metadata saved alongside outputs for reproducibility

### Typical QGIS workflow

1. **Surface Preparation** — Load your DSM (and optionally CDSM, DEM, land cover). The algorithm computes walls, SVF, and caches everything to a working directory.
2. **Tmrt Timeseries** — Point to the prepared surface directory and an EPW file. Select your date range, outputs, and run. Results are saved as GeoTIFFs and loaded into the QGIS canvas.
3. **Inspect results** — Use standard QGIS tools to style, compare, and export the output layers.

---

## Demos

Complete working scripts:

- **[demos/athens-demo.py](demos/athens-demo.py)** — Full workflow: rasterise tree vectors, load GeoTIFFs, run a multi-day timeseries, visualise summary grids.
- **[demos/bilbao-demo.py](demos/bilbao-demo.py)** — Valley urban canyon with `dsm_relative=True`, terrain-aware shadows, and `max_shadow_distance_m` for bounded horizontal reach.
- **[demos/madrid-demo.py](demos/madrid-demo.py)** — Automatic tiling stress test on a 500 M-pixel raster (55 km × 58 km at 2.5 m), exercising resource-aware tile sizing and the full timeseries path end-to-end.
- **[demos/solweig_gbg_test.py](demos/solweig_gbg_test.py)** — Gothenburg: surface preparation with SVF caching, timeseries calculation.

---

## Validation

SOLWEIG is validated against field radiation measurements from three sites in Gothenburg, Sweden (Lindberg et al. 2008, 2011). All geodata, measurements, and test scripts are checked into the repository and run as part of the test suite.

| Site                                  | Season          | Days |  Tmrt RMSE |   Tmrt R² |
| ------------------------------------- | --------------- | ---: | ---------: | --------: |
| Kronenhuset (courtyard, 1 m)          | Autumn          |    1 |     6.5 °C |      0.62 |
| Gustav Adolfs torg (open square, 2 m) | Autumn + Summer |    3 | 3.3-4.9 °C | 0.94-0.97 |
| GVC (university campus, 2 m)          | Summer          |    3 | 3.6-6.9 °C | 0.61-0.88 |

Anisotropic sky mode, matched daytime observation hours. Full details, radiation budget comparisons, and version history: **[Validation Report](VALIDATION.md)**.

> **Known systematic bias:** modelled downwelling longwave (L↓) sits
> ~19 to 45 W/m² above observations across all sites. This traces to the
> published Ldown formulation (Jonsson et al. 2006: the non-sky hemisphere is
> filled with wall emissions at air temperature, while real shaded walls are
> cooler) and is independent of run and sun position. See
> [VALIDATION.md § Ldown positive bias](VALIDATION.md#ldown-positive-bias).

---

## Citation

Adapted from [UMEP](https://github.com/UMEP-dev/UMEP-processing) by Fredrik Lindberg, Sue Grimmond, and contributors.

If you use SOLWEIG in your research, please cite the original model paper and the UMEP platform:

1. Lindberg F, Holmer B, Thorsson S (2008) SOLWEIG 1.0 – Modelling spatial variations of 3D radiant fluxes and mean radiant temperature in complex urban settings. _International Journal of Biometeorology_ 52, 697–713 [doi:10.1007/s00484-008-0162-7](https://doi.org/10.1007/s00484-008-0162-7)

2. Lindberg F, Grimmond CSB, Gabey A, Huang B, Kent CW, Sun T, Theeuwes N, Järvi L, Ward H, Capel-Timms I, Chang YY, Jonsson P, Krave N, Liu D, Meyer D, Olofson F, Tan JG, Wästberg D, Xue L, Zhang Z (2018) Urban Multi-scale Environmental Predictor (UMEP) – An integrated tool for city-based climate services. _Environmental Modelling and Software_ 99, 70-87 [doi:10.1016/j.envsoft.2017.09.020](https://doi.org/10.1016/j.envsoft.2017.09.020)

## Demo data

The Athens demo dataset (`demos/data/athens/`) uses the following sources:

- **DSM/DEM** — Derived from LiDAR data available via the [Hellenic Cadastre geoportal](https://www.ktimatologio.gr/)
- **Tree vectors** (`trees.gpkg`) — Derived from the [Athens Urban Atlas](https://land.copernicus.eu/local/urban-atlas) and municipal open data at [geodata.gov.gr](https://geodata.gov.gr/)
- **EPW weather** (`athens_2023.epw`) — Generated using Copernicus Climate Change Service information [2025] via [PVGIS](https://re.jrc.ec.europa.eu/pvg_tools/en/). Contains modified Copernicus Climate Change Service information; neither the European Commission nor ECMWF is responsible for any use that may be made of the Copernicus information or data it contains.

## License

GNU General Public License v3.0 — see [LICENSE](LICENSE).
