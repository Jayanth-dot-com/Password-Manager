"""Random password generator, using the operating system's secure randomness."""
import secrets
import string

SYMBOLS = "!#$%&()*+-=?@_"
GROUPS = (string.ascii_lowercase, string.ascii_uppercase, string.digits, SYMBOLS)
MIN_LENGTH = 12


def generate_password(length=20):
    if length < MIN_LENGTH:
        raise ValueError(f"Use at least {MIN_LENGTH} characters.")
    # One character from each group, so sites with composition rules accept it.
    chars = [secrets.choice(group) for group in GROUPS]
    chars += [secrets.choice("".join(GROUPS)) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)
