"""Domain errors with fixed, safe messages.

A message here is shown to (and logged by) the Nursery API. It never contains user text,
prompts, provider responses, URLs or credentials - only a stable ``code`` and a fixed sentence.
"""


class AIError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


def unauthorized() -> AIError:
    return AIError(401, "unauthorized", "The service credential is missing or invalid.")


def service_not_configured() -> AIError:
    return AIError(503, "service_not_configured", "The writing service is not configured.")


def model_not_configured() -> AIError:
    return AIError(503, "model_not_configured", "The writing model is not configured.")
