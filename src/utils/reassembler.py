import gc
import torch
import numpy as np
from src.config import MAX_FRAGMENTS
from src.models.fragment_classifier import FragmentClassifier
from src.models.sequencer import ContinuityScorer
from src.utils.genetic_optimizer import GeneticOptimizer
from src.utils.validators import get_validator
from src.utils.logger import logger

class Reassembler:
    def __init__(self, classifier_path, sequencer_path, device="cpu"):
        self.device = torch.device(device)
        
        self.classifier = FragmentClassifier().to(self.device)
        self.classifier.load_state_dict(
            torch.load(classifier_path, map_location=self.device, weights_only=True)
        )
        self.classifier.eval()
        
        self.sequencer = ContinuityScorer().to(self.device)
        self.sequencer.load_state_dict(
            torch.load(sequencer_path, map_location=self.device, weights_only=True)
        )
        self.sequencer.eval()

    def classify_blocks(self, blocks):
        np_blocks = np.array([np.frombuffer(b, dtype=np.uint8).copy() for b in blocks])
        tensors = torch.from_numpy(np_blocks).to(self.device)
        with torch.no_grad():
            outputs = self.classifier(tensors)
            _, predicted = torch.max(outputs, 1)
        result = predicted.cpu().numpy()
        del tensors, outputs
        return result

    def reassemble_file(self, blocks, file_type, beam_width=5, max_fragments=None):
        if not blocks:
            return b""

        limit = MAX_FRAGMENTS if max_fragments is None else max_fragments
        if len(blocks) > limit:
            logger.warning(
                "Reassembler: truncating cluster from %d to %d fragments "
                "(UNDELETE_MAX_FRAGMENTS=%d)",
                len(blocks),
                limit,
                limit,
            )
        blocks = blocks[:limit]
        n = len(blocks)
        # .copy() — torch requires writable arrays; frombuffer views are read-only
        block_tensors = [
            torch.from_numpy(np.frombuffer(b, dtype=np.uint8).copy()).to(self.device).unsqueeze(0)
            for b in blocks
        ]
        
        validator = get_validator(file_type)
        header_scores = []
        for i in range(n):
            score = validator.validate_magic(blocks[i])
            header_scores.append((score, i))
            
        header_scores.sort(key=lambda x: x[0], reverse=True)
        best_header_idx = header_scores[0][1]
        
        current_sequences = [(0, [best_header_idx])]
        
        for _ in range(n - 1):
            next_sequences = []
            for total_score, current_indices in current_sequences:
                last_idx = current_indices[-1]
                last_block = block_tensors[last_idx]
                
                for next_idx in range(n):
                    if next_idx not in current_indices:
                        next_block = block_tensors[next_idx]
                        with torch.no_grad():
                            continuity_score = self.sequencer(last_block, next_block).item()
                        
                        next_sequences.append((total_score + continuity_score, current_indices + [next_idx]))
            
            if not next_sequences:
                break
            next_sequences.sort(key=lambda x: x[0], reverse=True)
            current_sequences = next_sequences[:beam_width]
            
        best_indices = current_sequences[0][1]
        result = b"".join([blocks[i] for i in best_indices])
        del block_tensors, header_scores, current_sequences, next_sequences
        gc.collect()
        return result

    def reassemble_genetic(self, blocks, file_type):
        if not blocks:
            return b""
            
        validator = get_validator(file_type)
        optimizer = GeneticOptimizer(self.sequencer, validator, blocks)
        best_indices = optimizer.optimize()
        
        return b"".join([blocks[i] for i in best_indices])

    def __del__(self):
        """Ensure models are freed when Reassembler is garbage collected."""
        import gc
        if hasattr(self, 'classifier'):
            self.classifier.cpu()
            del self.classifier
        if hasattr(self, 'sequencer'):
            self.sequencer.cpu()
            del self.sequencer
        gc.collect()
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
