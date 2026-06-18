import torch
import torch.nn as nn
import torch.nn.functional as F

class FragmentClassifier(nn.Module):
    def __init__(self, num_classes=7, block_size=512):
        super(FragmentClassifier, self).__init__()
        self.block_size = block_size
        
        # 1D Convolutional layers
        self.conv1 = nn.Conv1d(1, 32, kernel_size=8, stride=4)
        self.conv2 = nn.Conv1d(32, 64, kernel_size=4, stride=2)
        self.conv3 = nn.Conv1d(64, 128, kernel_size=2, stride=1)
        
        self.pool = nn.MaxPool1d(2)
        
        # Fully connected layers
        # Input to fc1: (batch, 128, length)
        # Length after conv1: (512 - 8) / 4 + 1 = 127
        # Length after conv2: (127 - 4) / 2 + 1 = 62
        # Length after conv3: (62 - 2) / 1 + 1 = 61
        # Length after pool: 61 / 2 = 30
        
        self.fc1 = nn.Linear(128 * 30, 256)
        self.fc2 = nn.Linear(256, 128)
        self.fc3 = nn.Linear(128, num_classes)
        
        self.dropout = nn.Dropout(0.2)

    def forward(self, x):
        # x shape: (batch, 512) -> Needs to be (batch, 1, 512)
        x = x.unsqueeze(1).float() / 255.0  # Normalize to [0, 1]
        
        x = F.relu(self.conv1(x))
        x = F.relu(self.conv2(x))
        x = F.relu(self.conv3(x))
        x = self.pool(x)
        
        x = x.view(-1, 128 * 30)
        
        x = F.relu(self.fc1(x))
        x = self.dropout(x)
        x = F.relu(self.fc2(x))
        x = self.fc3(x)
        
        return x

if __name__ == "__main__":
    model = FragmentClassifier()
    dummy_input = torch.randn(8, 512)
    output = model(dummy_input)
    print(f"Output shape: {output.shape}") # (8, 4)
