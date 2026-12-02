"""The AI helpers every app shares besides Claude (attnd/claude.py): the error shown to people as is, OpenAI's
"this model isn't available" check (for the fallback model), token prices and the cost of a call (`token_cost`) and
the image model (`generate_image`: Studio's flyer and hero art, the home page's AI covers, showcase covers). Each
image is recorded in the AI credit ledger (docs/web/ai-credit.md). Studio's provider layer (studio/ai.py) uses the
same objects under the same names.
"""

import base64
from decimal import Decimal

from django.conf import settings


class AIError(Exception):
    """Shown to the organizer as is."""


def model_unavailable(exc):
    """True when an OpenAI error says the model itself can't be used (not found / no access), so the fallback model
    is worth a try. Other 400s (bad parameters, too long) are real errors."""
    from openai import NotFoundError
    if isinstance(exc, NotFoundError):
        return True
    text = str(exc).lower()
    return getattr(exc, 'code', None) == 'model_not_found' or (
        'model' in text and any(w in text for w in ('does not exist', 'not found', 'do not have access',
                                                     'does not have access', 'invalid model', 'unsupported model')))


# --- Token prices (settings.STUDIO_PRICES) and the cost of one call -------------------------------------------

def price(model):
    prices = settings.STUDIO_PRICES
    return prices.get(model) or prices['default']


CACHED_INPUT_FACTOR = 0.1  # cached input tokens cost a tenth of fresh ones (OpenAI and Anthropic cache reads)


CACHE_WRITE_FACTOR = 1.25  # Anthropic: 5-minute cache writes cost 1.25x fresh input


def token_cost(model, input_tokens, output_tokens, cached_tokens=0, cache_write_tokens=0):
    per_in, per_out = price(model)
    cached = min(max(cached_tokens, 0), input_tokens)
    written = min(max(cache_write_tokens, 0), input_tokens - cached)
    fresh = input_tokens - cached - written
    return Decimal(str(round((fresh + cached * CACHED_INPUT_FACTOR + written * CACHE_WRITE_FACTOR) * per_in / 1_000_000
                             + output_tokens * per_out / 1_000_000, 4)))


IMAGE_SIZES = {'portrait': '1024x1536', 'landscape': '1536x1024', 'square': '1024x1024'}


def generate_image(prompt, size='portrait', references=()):
    """PNG bytes from the image model. `references` = [(name, bytes, mime)] (organizer assets to build on).
    Returns (png_bytes, model)."""
    from openai import BadRequestError, NotFoundError, OpenAI
    client = OpenAI(timeout=300)
    models = [settings.STUDIO_IMAGE_MODEL] + ([settings.STUDIO_IMAGE_FALLBACK_MODEL]
                                              if settings.STUDIO_IMAGE_FALLBACK_MODEL else [])
    last_error = None
    for model in dict.fromkeys(models):
        try:
            from diagnostics import log
            with log.span('openai', 'images.edit' if references else 'images.generate', model=model):
                if references:
                    response = client.images.edit(model=model, image=list(references), prompt=prompt[:4000],
                                                  size=IMAGE_SIZES.get(size, IMAGE_SIZES['portrait']))
                else:
                    response = client.images.generate(model=model, prompt=prompt[:4000], n=1, quality='high',
                                                      size=IMAGE_SIZES.get(size, IMAGE_SIZES['portrait']))
        except (NotFoundError, BadRequestError) as exc:
            last_error = exc
            if model_unavailable(exc):
                continue
            raise AIError(f'Image generation failed: {exc}') from exc
        item = response.data[0]
        if getattr(item, 'b64_json', None):
            from credit import ledger
            ledger.record(cost=Decimal(str(settings.STUDIO_PRICES['image'])), model=model, provider='openai',
                          feature=(ledger.current().get('feature') or 'studio_images'))
            return base64.b64decode(item.b64_json), model
        raise AIError('The image model returned no image.')
    raise AIError(f'Image generation failed: {last_error}')
