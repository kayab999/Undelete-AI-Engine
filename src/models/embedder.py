import torch
import torch.nn as nn

class FragmentEmbedder(nn.Module):
    """
    Projects a 512B block into a 64D or 128D embedding space.
    Used for clustering related fragments.
    """
    def __init__(self, embedding_dim=64):
        super(FragmentEmbedder, self).__init__()
        
        self.encoder = nn.Sequential(
            nn.Conv1d(1, 32, kernel_size=8, stride=4),
            nn.ReLU(),
            nn.Conv1d(32, 64, kernel_size=4, stride=2),
            nn.ReLU(),
            nn.MaxPool1d(2),
            nn.Flatten(),
            nn.Linear(64 * 31, 256),
            nn.ReLU(),
            nn.Linear(256, embedding_dim)
        )

    def forward(self, x):
        # x shape: (batch, 512)
        x = x.unsqueeze(1).float() / 255.0
        return self.encoder(x)

if __name__ == "__main__":
    model = FragmentEmbedder()
    dummy = torch.randn(8, 512)
    out = model(dummy)
    print(f"Embedding shape: {out.shape}") # (8, 64)
