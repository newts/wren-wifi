"""Channel <-> frequency conversion."""

CHANNELS_24 = list(range(1, 15))
CHANNELS_5 = (list(range(36, 65, 4)) + list(range(100, 145, 4))
              + list(range(149, 178, 4)))
CHANNELS_6 = [2] + list(range(1, 234, 4))


def band_of(freq):
    """Return '2.4', '5', '6' or '' for a frequency in MHz."""
    if 2400 <= freq < 2500:
        return "2.4"
    if 4900 <= freq < 5925:
        return "5"
    if 5925 <= freq <= 7125:
        return "6"
    return ""


def to_freq(channel, band=None):
    """Frequency for a channel. 6 GHz numbers overlap, so ask with band='6'."""
    if band == "6":
        return 5935 if channel == 2 else 5950 + 5 * channel
    if channel == 14:
        return 2484
    if channel < 14:
        return 2407 + 5 * channel
    return 5000 + 5 * channel


def to_channel(freq):
    if freq == 2484:
        return 14
    if freq == 5935:
        return 2
    band = band_of(freq)
    if band == "2.4":
        return (freq - 2407) // 5
    if band == "5":
        return (freq - 5000) // 5
    if band == "6":
        return (freq - 5950) // 5
    return 0


def parse_hunt_list(text):
    """Turn '1, 6, 36-48, 5180, 6g5' into a list of frequencies.

    Raises ValueError naming the first item that makes no sense.
    """
    freqs = []
    for item in text.replace(";", ",").split(","):
        item = item.strip().lower()
        if not item:
            continue
        band, body = None, item
        if body.startswith("6g"):
            band, body = "6", body[2:].lstrip(":")
        try:
            low, _, high = body.partition("-")
            low = int(low)
            high = int(high) if high else low
        except ValueError:
            raise ValueError(f"'{item}' is not a channel or frequency") from None
        if low == high and band_of(low):
            found = [low]
        else:
            known = CHANNELS_6 if band == "6" else CHANNELS_24 + CHANNELS_5
            found = [to_freq(c, band) for c in known if low <= c <= high]
        if not found:
            raise ValueError(f"'{item}' is not a known channel or frequency")
        freqs += [f for f in found if f not in freqs]
    if not freqs:
        raise ValueError("Enter at least one channel, for example 1, 6, 11")
    return freqs
