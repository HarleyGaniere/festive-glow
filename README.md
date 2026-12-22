# Festive Glow for Home Assistant

Switches holiday lights on and off around your day: on when you wake up or at a time you choose, off at bedtime and while nobody's home, and on right away if the security alarm goes off.

Your Christmas tree, a light-up snowman or a string of outdoor lights doesn't need to be smart. Plug it into a smart plug or outlet and Festive Glow runs it. Smart lights work too, with brightness, dimming before bedtime and effects.

Add it once for each group of lights you want to run separately, such as **Indoor Christmas Lights** and **Outdoor Christmas Lights**.

## Features

* **On when you wake up.** Pick the Next alarm sensors from the Home Assistant app on your phones, and the lights come on the moment an alarm rings.
* **On at a set time or at sunset.** Each group turns on at a time you choose, or at sunset with an offset (for example 15 minutes before). A wake-up alarm can turn them on earlier.
* **Off at bedtime.** The lights turn off at bedtime and stay off until they next turn on. Bedtime can be after midnight.
* **Off while nobody's home.** Pick people or device trackers, and while all of them are away the lights turn off. They come back on when someone gets home, unless it's bedtime.
* **On when the alarm goes off.** Pick alarm panels, and while one is going off the lights turn on at full brightness, whatever the time, and stay on for a while afterwards (15 minutes by default).
* **Off at sunrise.** For outdoor lights that a wake-up alarm turned on in the dark.
* **Smart lights.** Set a brightness and an effect, and dim them a while before bedtime. Plugs and switches simply turn on and off.
* **Holiday season.** Optionally only run between two dates, like November 15 to January 15, and leave the plug alone the rest of the year.
* **Leaves you in charge.** When someone switches the lights by hand, it leaves them alone until the next scheduled change instead of fighting them. **Turn on** and **Turn off** buttons do the same from a dashboard or a voice assistant, and **Back to schedule** undoes either right away.
* **Safe by design.** An unavailable plug or light changes nothing, an unknown person counts as home, and it only sends a command when a light isn't already doing what it should.

## Install

### With the Marketplace (Home Assistant 2026.11 and Later)

1. Open **Settings, Marketplace** and search for **Festive Glow**.
2. Install it and follow the setup prompts.

### With HACS (Older Home Assistant Versions)

1. Open HACS and search for **Festive Glow**.
2. Download it and restart Home Assistant.

### If It Doesn't Show Up in a Search

Add it by its address instead:

* **Marketplace:** choose **Add from link** (needs a connected GitHub account) and enter `HarleyGaniere/festive-glow`.
* **HACS:** open the menu, choose **Custom repositories**, and add `https://github.com/HarleyGaniere/festive-glow` as type **Integration**.

### Manually (Also for Container Installs)

1. Copy the folder `custom_components/festive_glow` into the `custom_components` folder inside your Home Assistant configuration folder. For a container install this is the folder you mount at `/config`.
2. Restart Home Assistant.

### Add It

1. Go to **Settings, Devices & services, Add integration** and search for **Festive Glow**.
2. Name the group, like **Indoor Christmas Lights**, pick its lights, and choose whether they turn on at a set time or at sunset.
3. Open **Configure** for wake-up alarms, bedtime, nobody home, the security alarm and the rest.

Add it once for each group of lights.

## Settings

All settings are on one screen, in sections:

* **Lights:** the plugs, outlets, switches or smart lights, plus brightness and an effect for smart lights.
* **Turning On:** at a set time or at sunset, the time, minutes after sunset (negative for before), and wake-up alarms.
* **Turning Off:** bedtime, the people to watch, turn off at sunrise, and how long before bedtime to dim smart lights and how far.
* **Security Alarm:** the alarm panels to watch and how long to stay on once the alarm stops.
* **Season:** on or off, and the first and last day as month-day, like `11-15` and `01-15`. The season can cross New Year.

### What Comes First

1. A security alarm going off: on, at full brightness.
2. **Turn on** or **Turn off**, until the next scheduled change.
3. Someone switching the lights by hand: left alone until the next scheduled change.
4. Outside the season: left alone.
5. Nobody home: off.
6. The schedule: on from the time, sunset or a wake-up alarm, whichever came last, until bedtime or sunrise.

Everyone leaving home cancels 2 and 3, so the lights never stay on in an empty house because of an earlier button press.

## Entities

For each group the integration creates one device with:

* `sensor.<name>_status`: what the lights are set to do and why, such as `On since 07:00 until 22:00`. Its attributes show the next change, any button or manual hold, the security alarm, whether it's the season, and the last wake-up alarm.
* `switch.<name>_automatic_control`: on, it runs the lights; off, it leaves them alone. Remembered across restarts.
* `button.<name>_turn_on` and `button.<name>_turn_off`: on or off now, until the next scheduled change.
* `button.<name>_back_to_schedule`: undo a button press or a manual hold right away.

## Wake-Up Alarms

The Home Assistant app on Android has a **Next alarm** sensor (turn it on in the app under **Settings, Companion app, Manage sensors**). Pick it under **Turning On**. When the alarm time arrives, the lights come on. Some phones also report reminders or other apps' alarms as the next alarm; the app's sensor settings let you limit it to your clock app.

Any sensor that holds a time works the same way, so a calendar or a helper can turn the lights on too.

## Not Included Yet

* Separate weekday and weekend times.
* A gentle fade on for smart lights that support transitions.

## Development

```bash
python -m venv venv && . venv/bin/activate
pip install pytest-homeassistant-custom-component ruff
pytest
```

The decisions live in `custom_components/festive_glow/engine.py` and have no Home Assistant dependency, so they're easy to test and reuse.

## License

GPL-3.0, see `LICENSE`.
