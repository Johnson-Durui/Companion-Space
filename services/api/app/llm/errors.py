from app.providers.errors import ProviderProtocolError


class LLMOutputError(ProviderProtocolError):
    def __init__(
        self, *, public_detail: str, finish_reason: str | None = None, prompt_name: str | None = None,
        answered: bool = True,
    ) -> None:
        super().__init__(provider="gateway", public_detail=public_detail)
        self.finish_reason = finish_reason
        self.prompt_name = prompt_name
        self.answered = answered
        if finish_reason == "length":
            self.public_code = "provider_output_truncated" if answered else "provider_thought_too_long"
        else:
            self.public_code = "provider_output_invalid"
