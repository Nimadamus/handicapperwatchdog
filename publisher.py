"""Who publishes this site, in one place, for the JSON-LD on every page."""
ROOT = 'https://handicapperwatchdog.com/'
# Put only real profiles that Handicapper Watchdog controls here, as full URLs. None exists yet, and an empty list prints no sameAs.
SOCIAL_PROFILES = ()


def ref():
    """The short form used as author and publisher on a page."""
    return {'@type': 'Organization', '@id': ROOT + '#organization', 'name': 'Handicapper Watchdog', 'url': ROOT}


def full():
    """The complete description. Every line can be checked on the public site."""
    out = dict(ref(), logo={'@type': 'ImageObject', 'url': ROOT + 'watchdog-gold.png'},
               description='Grades public sports picks after the game and reviews paid pick services from cited sources.',
               publishingPrinciples=ROOT + 'about.html#standards', correctionsPolicy=ROOT + 'about.html#standards',
               contactPoint={'@type': 'ContactPoint', 'contactType': 'corrections and right of reply', 'url': ROOT + 'contact.html'})
    if SOCIAL_PROFILES:
        out['sameAs'] = list(SOCIAL_PROFILES)
    return out
