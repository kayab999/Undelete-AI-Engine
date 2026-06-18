import torch
import torch.nn as nn

class ContinuityScorer(nn.Module):
    """
    Given two 512-byte blocks, predicts a score [0, 1] 
    indicating if block B logically follows block A.
    """
    def __init__(self):
        super(ContinuityScorer, self).__init__()
        
        # Shared feature extractor (1D CNN)
        self.feature_extractor = nn.Sequential(
            nn.Conv1d(1, 32, kernel_size=8, stride=4),
            nn.ReLU(),
            nn.Conv1d(32, 64, kernel_size=4, stride=2),
            nn.ReLU(),
            nn.MaxPool1d(2),
            nn.Flatten()
        )
        
        # Calculate flattened size
        # (512-8)/4 + 1 = 127
        # (127-4)/2 + 1 = 62
        # 62/2 = 31
        # Flattened: 64 * 31 = 1984
        
        self.fc = nn.Sequential(
            nn.Linear(1984 * 2, 512),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(512, 128),
            nn.ReLU(),
            nn.Linear(128, 1),
            nn.Sigmoid()
        )

    def forward(self, block_a, block_b):
        # block_a, block_b: (batch, 512)
        feat_a = self.feature_extractor(block_a.unsqueeze(1).float() / 255.0)
        feat_b = self.feature_extractor(block_b.unsqueeze(1).float() / 255.0)
        
        combined = torch.cat((feat_a, feat_b), dim=1)
        score = self.fc(combined)
        return score

if __name__ == "__main__":
    model = ContinuityScorer()
    a = torch.randn(8, 512)
    b = torch.randn(8, 512)
    out = model(a, b)
    print(f"Score shape: {out.shape}") # (8, 1)
