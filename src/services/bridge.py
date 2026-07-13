from abc import ABC, abstractmethod

class ModelBackend(ABC):
    @abstractmethod
    def complete(self, prompt: str, max_tokens: int = 128) -> str:
        pass

class LocalBackend(ModelBackend):
    def __init__(self, model_path: str, n_ctx: int = 2048, n_threads: int | None = None):
        try:
            from llama_cpp import Llama
            self.llm = Llama(
                model_path=model_path,
                n_ctx=n_ctx,
                n_threads=n_threads,
                verbose=False,
            )
        except ImportError:
            raise ImportError("llama-cpp-python not installed. Run 'pip install llama-cpp-python'")

    def complete(self, prompt: str, max_tokens: int = 128) -> str:
        try:
            output = self.llm.create_chat_completion(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a forensic data recovery expert. "
                            "Follow instructions precisely and return only the requested output."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=max_tokens,
                temperature=0.1,
                stop=["\n"],
            )
            return output["choices"][0]["message"]["content"].strip()
        except Exception:
            output = self.llm(prompt, max_tokens=max_tokens, stop=["\n"])
            return output["choices"][0]["text"].strip()

class CloudBackend(ModelBackend):
    def __init__(self, api_key: str, model_name: str = "openai/gpt-3.5-turbo"):
        self.api_key = api_key
        self.model_name = model_name
        try:
            import openai
            self.client = openai.OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=api_key,
            )
        except ImportError:
            raise ImportError("openai not installed. Run 'pip install openai'")

    def complete(self, prompt: str, max_tokens: int = 128) -> str:
        response = self.client.chat.completions.create(
            model=self.model_name,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=max_tokens
        )
        return response.choices[0].message.content.strip()

import re

class RepairBridge:
    def __init__(self, backend: ModelBackend, max_header_size=512):
        self.backend = backend
        self.max_header_size = max_header_size
        self.hex_pattern = re.compile(r"^[0-9a-fA-F]+$")

    def repair_header(self, fragment_hex: str, file_type: str) -> str:
        """
        Uses LLM to 'hallucinate' the missing bytes based on the binary texture.
        Includes OOM mitigation and robust regex extraction.
        """
        prompt = f"""### Instruction:
You are a forensic data recovery expert. The following hex data is the beginning of a {file_type} file fragment, but the header is corrupted.
Generate exactly the missing header bytes in hex format that will allow this file to be opened. 
Consider the file type specifics (e.g., JPEG SOI, PNG IHDR, ZIP PK header).
Return ONLY the hex string, no explanation.

### Binary Fragment (Hex):
{fragment_hex[:256]}

### Missing Header Hex:"""
        
        # Request a limited amount of tokens to prevent OOM
        # 512 bytes is roughly 1024 hex chars
        raw_output = self.backend.complete(prompt, max_tokens=256).strip()
        
        # 1. Extraction: Look for the longest hex string in the response
        # This handles cases where the LLM is "chatty" (e.g., "Here is the hex: FFD8...")
        # Remove potential prefixes/formatting
        cleaned_output = raw_output.replace(" ", "").replace("0x", "").replace("\n", "")
        match = re.search(r'([0-9a-fA-F]{4,})', cleaned_output)
        
        if not match:
            print(f"Warning: AI output contained no valid hex sequence: {raw_output[:50]}...")
            return ""
            
        sanitized = match.group(1).lower()
        
        # 2. Limit size: Truncate if larger than 512 bytes (1024 chars)
        if len(sanitized) > self.max_header_size * 2:
            print(f"Warning: AI header too long ({len(sanitized)//2} bytes). Truncating.")
            sanitized = sanitized[:self.max_header_size * 2]
            
        return sanitized

if __name__ == "__main__":
    # Example usage:
    # from src.config import REPAIRER_PATH
    # backend = LocalBackend(str(REPAIRER_PATH))
    # bridge = RepairBridge(backend)
    # print(bridge.repair_header("48656c6c6f", "JPEG"))
    pass
