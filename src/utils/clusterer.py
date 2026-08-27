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

    P2-4: if no embedder weights exist, cluster by physical runs (not random Conv1d).
    """
    def __init__(self, model_path=None, device="cpu"):
        from pathlib import Path
        from src.utils.logger import logger

        self.device = torch.device(device)
        self.model_path = Path(model_path) if model_path else None
        self.embedder = None
        self._use_embedder = False
        if model_path and Path(model_path).exists():
            try:
                self.embedder = FragmentEmbedder().to(self.device)
                self.embedder.load_state_dict(
                    torch.load(model_path, map_location=self.device, weights_only=True)
                )
                self.embedder.eval()
                self._use_embedder = True
            except Exception as e:
                logger.warning(f"FragmentClusterer: failed to load embedder {model_path}: {e} — fallback to physical runs")
                self.embedder = None
        else:
            # No weights file — physical-run fallback, audit via logger
            if model_path:
                logger.info(f"FragmentClusterer: no embedder weights at {model_path} — using physical-run clustering (audit)")
            # Do not create random embedder; keep None to avoid silent random weights
            self.embedder = None

    def cluster(self, blocks, indices=None, eps=None, min_samples=2, alpha=0.1):
        if not blocks:
            return {}
        # P2-4: no embedder weights → physical-run clustering (audit)
        if not self._use_embedder or self.embedder is None:
            from src.utils.logger import logger

            logger.info("FragmentClusterer: physical-run fallback (no embedder weights)")
            if indices is not None:
                # Group by contiguous disk indices
                sorted_pairs = sorted(zip(indices, range(len(blocks))), key=lambda x: x[0])
                runs: dict[int, list[int]] = {}
                cur: list[int] = []
                prev_idx = None
                cid = 0
                for block_idx, local_i in sorted_pairs:
                    if prev_idx is None or block_idx == prev_idx + 1:
                        cur.append(local_i)
                    else:
                        runs[cid] = cur
                        cid += 1
                        cur = [local_i]
                    prev_idx = block_idx
                if cur:
                    runs[cid] = cur
                return runs
            # No indices: each block its own cluster
            return {i: [i] for i in range(len(blocks))}
            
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
        if hasattr(self, 'embedder') and self.embedder is not None:
            try:
                self.embedder.cpu()
            except Exception:
                pass
            del self.embedder
        gc.collect()
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
