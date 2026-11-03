<!-- Copyright (c) 2026 Andreas Planer - https://github.com/next81/findmy2mqtt -->
<!-- Licensed under the PolyForm Strict License 1.0.0: https://polyformproject.org/licenses/strict/1.0.0 -->

# findmy2mqtt

`findmy2mqtt` verbindet Apple Wo ist? / Find My über `pyicloud` mit MQTT.

Das Projekt wurde speziell für FHEM entwickelt, die MQTT-Schnittstelle ist jedoch systemunabhängig und kann auch mit Home Assistant, openHAB, Node-RED oder eigenen MQTT-Anwendungen verwendet werden.

> `findmy2mqtt` ist keine offizielle Apple-Integration. Änderungen an Apples iCloud-/Find-My-Webdiensten können die Funktion beeinflussen.

## Architektur

```text
Apple iCloud / Find My
          |
          | HTTPS
          |
       pyicloud
          |
          | API
          |
     findmy2mqtt
          |
          | MQTT
          |
      MQTT Broker
          |
          +-- FHEM
          +-- Home Assistant
          +-- openHAB
          +-- Node-RED
          +-- andere MQTT-Consumer
```

Bei FHEM kann `MQTT2_SERVER` direkt als MQTT-Broker verwendet werden.

## Funktionen

- mehrere Apple-Accounts in einem Daemon
- iPhone, iPad, Apple Watch, Mac und weitere Geräte aus Apples normalem Find-My-Gerätedienst
- Standort mit Latitude/Longitude, Genauigkeit und Zeitstempel
- Kennzeichnung veralteter Standortdaten
- Akkustand und Akkustatus, sofern Apple diese liefert
- Gerätemodell und Geräteklasse
- Home-Assistant-MQTT-Discovery für Status, Standort und Kommandos
- Apple-Login mit 2FA
- persistente iCloud-Sessions
- `locate` per CLI über Gerätenamen oder `deviceId`
- `locate` per MQTT
- `message` per CLI und MQTT
- systemd-Service

### Noch nicht unterstützt

- AirTags
- Drittanbieter-Find-My-Items
- Apple-Accounts, die für die Anmeldung einen Hardware-Sicherheitsschlüssel verlangen
- Apples veraltete Zwei-Schritt-Authentifizierung (2SA); unterstützt wird nur 2FA/HSA2

## MQTT-Topic-Schema

Alle gerätebezogenen Topics folgen demselben Schema:

```text
findmy/<account>/<deviceId>/<befehl>
```

`deviceId` ist die von findmy2mqtt topic-sicher kodierte Apple-Geräte-ID.

Beispiele:

```text
findmy/person1/ABCDEF123456/state
findmy/person1/ABCDEF123456/locate
findmy/person1/ABCDEF123456/message
```

Enthält die `deviceId` Zeichen wie `/` oder `=`, kodiert findmy2mqtt sie im
Topic beispielsweise als `%2F` oder `%3D`. FHEM maskiert das Prozentzeichen in
einer automatisch erzeugten `readingList` als `\x25`. Auch diese Schreibweise
kann in `devicetopic` übernommen werden; findmy2mqtt dekodiert sie beim Empfang
von `locate`- und `message`-Kommandos.

### Status

Der Status wird nicht retained unter folgendem Topic publiziert:

```text
findmy/<account>/<deviceId>/state
```

Beispiel-Payload:

```json
{
  "state": "located",
  "name": "Person1 iPhone",
  "account": "person1",
  "deviceId": "ABCDEF123456",
  "deviceClass": "iPhone",
  "model": "iPhone17,1",
  "modelName": "iPhone 16 Pro",
  "battery": 83,
  "batteryStatus": "NotCharging",
  "latitude": 52.123456,
  "longitude": 9.123456,
  "accuracy": 8,
  "locationTime": "2026-08-13 10:30:00",
  "locationTimestamp": 1786609800,
  "locationOld": 0
}
```

Fehlende Werte werden nicht publiziert.

### Locate per MQTT

```text
findmy/<account>/<deviceId>/locate
```

Beispiel:

```text
findmy/person1/ABCDEF123456/locate
```

Eine Payload wird nicht benötigt. Command-Nachrichten dürfen nicht retained gesendet werden; retained Commands werden ignoriert.

### Message per MQTT

```text
findmy/<account>/<deviceId>/message
```

Einfache Text-Payload:

```text
Fenster ist noch offen
```

Optional als JSON-Payload:

```json
{
  "subject": "alert",
  "message": "Fenster ist noch offen",
  "sound": true,
  "vibrate": true,
  "strobe": false
}
```

Command-Nachrichten dürfen nicht retained gesendet werden; retained Commands werden ignoriert.

## MQTT-Client-ID

Jedes Apple-Gerät erhält eine persistente MQTT-Client-ID aus Apple-Account und `deviceId`, z. B.:

```text
fm_person1_6cc1460c2a
```

Der Anzeigename ist nicht Bestandteil der MQTT-Identität.

## Home Assistant MQTT Discovery

Beim ersten erfolgreichen Geräte-Poll nach dem Programmstart publiziert
findmy2mqtt für jedes Apple-Gerät eine zusammengefasste MQTT-Device-Discovery-
Konfiguration:

```text
homeassistant/device/<mqttClientId>/config
```

Die Discovery-Konfiguration enthält Entities für alle möglichen Felder des
`/state`-Payloads, einen GPS-`device_tracker`, einen `locate`-Button und eine
Texteingabe für `message`. Sie wird retained publiziert, enthält aber selbst
keine Standort- oder Statuswerte. Die eigentlichen `/state`-Nachrichten bleiben
nicht retained.

Der Home-Assistant-Discovery-Prefix ist standardmäßig `homeassistant` und kann
über `mqtt.discoveryPrefix` an die MQTT-Einstellung in Home Assistant angepasst
werden.

## Projektstruktur

- `findmy2mqtt.py` – Start, Logging und Signalbehandlung
- `lib/apple.py` – `pyicloud`, Apple-Login, 2FA, Sessions, Geräte und Locate
- `lib/bridge.py` – Polling, Command-Queue und Apple?MQTT-Orchestrierung
- `lib/cli.py` – Kommandozeile
- `lib/config.py` – Konfiguration, Accounts und Credential-Pfade
- `lib/device.py` – Normalisierung der Apple-Gerätedaten
- `lib/mqtt.py` – MQTT-Status-Publisher und Command-Subscriber
- `lib/utils.py` – allgemeine Hilfsfunktionen

## Installation auf Raspberry Pi OS / Raspbian

### 1. Systempakete installieren

```bash
sudo apt update
sudo apt install -y \
  ca-certificates \
  python3 \
  python3-full \
  python3-pip \
  python3-venv
```

### 2. Projekt laden

Repository klonen oder herunterladen und in das Projektverzeichnis wechseln:

```bash
cd findmy2mqtt
```

### 3. Installieren

```bash
sudo ./install.sh
```

Installiert werden unter anderem:

```text
/opt/findmy2mqtt/
/etc/findmy2mqtt/config.yaml
/var/lib/findmy2mqtt/
/etc/systemd/system/findmy2mqtt.service
/usr/local/bin/findmy2mqtt
```

Zusätzlich werden der Systembenutzer `findmy2mqtt` und ein Python-venv unter `/opt/findmy2mqtt/venv/` angelegt.

## Konfiguration

Standardpfad:

```text
/etc/findmy2mqtt/config.yaml
```

Beispiel:

```yaml
stateDir: /var/lib/findmy2mqtt
pollInterval: 300

mqtt:
  host: 127.0.0.1
  port: 1883
  username:
  password:
  passwordFile:
  tls: false
  keepalive: 60
  topicPrefix: findmy
  discoveryPrefix: homeassistant
  qos: 0

accounts:
  - name: person1
    appleId: person1@example.com
    passwordFile: person1.password
    familyDevices: false

  - name: person2
    appleId: person2@example.com
    passwordFile: person2.password
    familyDevices: false
```

`familyDevices` legt fest, ob über die Apple-Familie freigegebene Geräte für den Account mit abgefragt werden.

## CLI

Die Standardkonfiguration `/etc/findmy2mqtt/config.yaml` wird automatisch verwendet:

```bash
sudo findmy2mqtt password person1
sudo findmy2mqtt auth person1
sudo findmy2mqtt devices person1
sudo findmy2mqtt locate person1 "Person1 iPhone"
sudo findmy2mqtt locate person1 ABCDEF123456
sudo findmy2mqtt message person1 ABCDEF123456 alert "Fenster ist noch offen"
sudo findmy2mqtt message person1 ABCDEF123456 alert "Alarm" --sound --vibrate --strobe
sudo findmy2mqtt check
sudo findmy2mqtt once
```

Eine abweichende Konfiguration kann mit `--config` angegeben werden:

```bash
sudo findmy2mqtt --config /pfad/config.yaml devices person1
```

Passwörter werden unter `/var/lib/findmy2mqtt/credentials/`, Sessions unter `/var/lib/findmy2mqtt/sessions/<account>/` gespeichert.

Beim 2FA-Login kann der Versuch über ein vertrauenswürdiges Apple-Gerät bis zu
30 Sekunden dauern, bevor pyicloud auf SMS zurückfällt. Währenddessen auf die
Eingabeaufforderung für den Bestätigungscode warten und nicht vorzeitig Enter
drücken. Während der Wartezeit eingegebene Zeichen werden vor der eigentlichen
Code-Eingabe verworfen.

Bricht die Prüfung über ein vertrauenswürdiges Gerät mit einem Bridge-Fehler ab
(zum Beispiel `Trusted-device bridge step 4 failed with status 403`), startet
`findmy2mqtt auth` eine frische 2FA-Anmeldung und fordert bevorzugt einen neuen
SMS-Code an, sofern Apple diese Zustellung für den Account anbietet. Erst nach
der angezeigten Zustellung den dazugehörigen neuen Code eingeben. Ohne SMS-Route
wird die Geräteprüfung mit neuer Challenge wiederholt. Insgesamt sind höchstens
drei Code-Prüfungen erlaubt; Bridge-Abbrüche zählen dabei mit. Ein Bridge-Fehler
allein bedeutet nicht, dass ein falscher Code eingegeben wurde.

Für eine erneute Anmeldung im Dauerbetrieb den Dienst vorher anhalten, damit
Daemon und CLI nicht gleichzeitig die Sessiondateien desselben Accounts ändern:

```bash
sudo systemctl stop findmy2mqtt
sudo findmy2mqtt auth person1
sudo findmy2mqtt devices person1
sudo systemctl start findmy2mqtt
```

Die Sessiondateien müssen für diesen Wiederholungsablauf nicht gelöscht werden.

## Dauerbetrieb

```bash
sudo systemctl enable --now findmy2mqtt
```

Status:

```bash
systemctl status findmy2mqtt
```

Log:

```bash
journalctl -u findmy2mqtt -f
```

## FHEM

Ein vorhandener `MQTT2_SERVER` kann direkt als Broker verwendet werden. `readingList` verarbeitet das eingehende `/state`-Topic, `setList` publiziert `/locate` und `/message`.

### Vollständiges FHEM-Gerätebeispiel

Beispiel für Account `person1`, `deviceId` `ABCDEF123456`, MQTT-Client-ID `fm_person1_b5b2d80bb3` und `MQTT2_FHEM_Server`:

```text
defmod FindMy_person1_iPhone MQTT2_DEVICE fm_person1_b5b2d80bb3
attr FindMy_person1_iPhone IODev MQTT2_FHEM_Server
attr FindMy_person1_iPhone alias Person1 iPhone
attr FindMy_person1_iPhone group Find My
attr FindMy_person1_iPhone devStateIcon (0|1)\d?:measure_battery_0@red [2-3]\d+:measure_battery_25@orange [4-6]\d+:measure_battery_50@green [7-8]\d+:measure_battery_75@green (9\d+|100).*:measure_battery_100@green
attr FindMy_person1_iPhone icon it_smartphone
attr FindMy_person1_iPhone room Anwesenheit
attr FindMy_person1_iPhone devicetopic findmy/person1/ABCDEF123456
attr FindMy_person1_iPhone readingList fm_person1_b5b2d80bb3:findmy/person1/ABCDEF123456/state:.* { json2nameValue($EVENT) }
attr FindMy_person1_iPhone setList locate:noArg $DEVICETOPIC/locate 1\
message:textField $DEVICETOPIC/message
attr FindMy_person1_iPhone webCmd locate
attr FindMy_person1_iPhone stateFormat { my $s=ReadingsVal($name,"state","unknown");; my $b=ReadingsNum($name,"battery","-");; return "$b\$s";; }
```

Mögliche Readings:

```text
state              located
name               Person1 iPhone
account            person1
deviceId           ABCDEF123456
deviceClass        iPhone
model              iPhone17,1
modelName          iPhone 16 Pro
battery            83
batteryStatus      NotCharging
latitude           50.123456
longitude          9.123456
accuracy           8
locationTime       2026-08-13 10:30:00
locationTimestamp  1786609800
locationOld        0
```

`set FindMy_person1_iPhone locate` publiziert auf:

```text
findmy/person1/ABCDEF123456/locate
```

`set FindMy_person1_iPhone message <text>` publiziert auf:

```text
findmy/person1/ABCDEF123456/message
```
