from src.utils.validator_base import FileValidator

class PDFValidator(FileValidator):
    def __init__(self):
        super().__init__("application/pdf")

    def validate(self, data: bytes) -> float:
        if not data.startswith(b"%PDF"):
            return 0.0
        
        score = self.validate_magic(data)
        if b"%%EOF" in data:
            score += 0.5
        return score

def register():
    return "pdf", PDFValidator()
