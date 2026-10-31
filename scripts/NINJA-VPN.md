# ninja-vpn.py — drive Ninja VPN over adb

`app.ninjavpn.android` has no CLI or API; this script drives its country picker over
adb with uiautomator dumps and input taps. Live copy: `~/ninja-vpn.py` on the phone.

```bash
python3 ninja-vpn.py status          # tunnel up/down, remembered country, egress IP
python3 ninja-vpn.py list            # free countries in app order, * = last used
python3 ninja-vpn.py next            # connect the next free country
python3 ninja-vpn.py switch Serbia   # jump to a named country
python3 ninja-vpn.py scan            # re-read the whole list from the app
python3 ninja-vpn.py --self-test     # parser check, no phone needed
```

State lives in `~/.ninja-vpn-state.json` (country order + last used).

## Dark switching (2026-10-31)

Android ignores taps while the display is fully off, so a screen-off tap is
impossible. Instead the script wakes the panel at **brightness 0** (manual mode
pinned): the screen never visibly lights up, and taps still work. When done it
puts the phone back to sleep and restores the original brightness and
auto-brightness mode.

## Zombie self-heal (2026-10-31)

If a previous run is interrupted, its `app_process` client can leave its
UiAutomation registered on the device; every later `uiautomator dump` then dies
with `Killed` / `IllegalStateException: UiAutomationService ... already
registered!`. `dump()` now detects that, kills the stale shell-uid `app_process`
(`zombie_off()`), and retries.

## Preconditions & failure modes

See the `ninja-vpn` skill doc on the phone
(`~/.config/opencode/skills/ninja-vpn/SKILL.md`) for the full list: adb must see
the phone, a secure PIN keyguard blocks it, premium countries are skipped,
`switch.sh` (always-on VPN) is a separate mechanism.
