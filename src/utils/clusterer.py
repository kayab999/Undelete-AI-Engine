import gc
import numpy as np
import torch
from sklearn.cluster import DBSCAN
from src.models.embedder import FragmentEmbedder
from src.config import MIN_EPS

class FragmentClusterer:
    """
    Groups fragments of the same type into potential individual files 
    using Density-Based Clustering (DBSCAN).
    """
    def __init__(self, model_path=None, device="cpu"):
        self.device = torch.device(device)
        self.embedder = FragmentEmbedder().to(self.device)
        if model_path:
            self.embedder.load_state_dict(
                torch.load(model_path, map_location=self.device, weights_only=True)
            )
        self.embedder.eval()

    def cluster(self, blocks, indices=None, eps=None, min_samples=2, alpha=0.1):
        if not blocks:
            return {}
            
        np_blocks = np.array([np.frombuffer(b, dtype=np.uint8).copy() for b in blocks])
        tensors = torch.from_numpy(np_blocks).to(self.device)
        
        with torch.no_grad():
            embeddings = self.embedder(tensors).cpu().numpy()
        
        del tensors, np_blocks
            
        if eps is None:
            variance = np.var(embeddings, axis=0).mean()
            eps = max(MIN_EPS, np.sqrt(variance) * 0.5)

        if indices is not None:
            from sklearn.metrics.pairwise import euclidean_distances
            dist_matrix = euclidean_distances(embeddings)
            
            idx_array = np.array(indices).reshape(-1, 1)
            phys_dist = euclidean_distances(idx_array)
            if phys_dist.max() > 0:
                phys_dist = phys_dist / phys_dist.max()
            
            weighted_dist = dist_matrix * (1 + alpha * phys_dist)
            del dist_matrix, phys_dist, idx_array
            
            clustering = DBSCAN(eps=eps, min_samples=min_samples, metric='precomputed').fit(weighted_dist)
            del weighted_dist
        else:
            clustering = DBSCAN(eps=eps, min_samples=min_samples).fit(embeddings)
            
        labels = clustering.labels_
        del embeddings, clustering
        
        clusters = {}
        for idx, label in enumerate(labels):
            if label not in clusters:
                clusters[label] = []
            clusters[label].append(idx)
            
        del labels
        gc.collect()
        return clusters

    def __del__(self):
        """Ensure embedder is freed when clusterer is garbage collected."""
        if hasattr(self, 'embedder'):
            self.embedder.cpu()
            del self.embedder
        gc.collect()
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
