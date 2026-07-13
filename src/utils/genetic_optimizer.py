import random
import torch
import numpy as np
from src.config import MAX_FRAGMENTS
from src.utils.logger import logger

class GeneticOptimizer:
    def __init__(self, sequencer, validator, blocks, population_size=None, generations=None, seed=42):
        self.sequencer = sequencer
        self.validator = validator
        if len(blocks) > MAX_FRAGMENTS:
            logger.warning(
                "GeneticOptimizer: truncating cluster from %d to %d fragments "
                "(UNDELETE_MAX_FRAGMENTS=%d)",
                len(blocks),
                MAX_FRAGMENTS,
                MAX_FRAGMENTS,
            )
            blocks = blocks[:MAX_FRAGMENTS]
        self.blocks = blocks
        self.n = len(blocks)
        
        # 1. Seeding for forensic reproducibility
        self.seed = seed
        random.seed(seed)
        np.random.seed(seed)
        torch.manual_seed(seed)

        # 2. Dynamic parameter calculation based on problem size (N)
        # Generations = max(50, n * 3), Population = max(50, n * 2)
        self.pop_size = population_size or max(50, self.n * 2)
        self.generations = generations or max(50, self.n * 3)
        
        # Pre-convert blocks to tensors for speed (.copy() for writable buffers)
        device = next(sequencer.parameters()).device
        self.block_tensors = [
            torch.from_numpy(np.frombuffer(b, dtype=np.uint8).copy()).to(device).unsqueeze(0)
            for b in blocks
        ]
        
        # 3. Pre-compute Continuity Matrix (Forensic Optimization)
        # This speeds up fitness calculation from O(Model) to O(1) per transition
        self.continuity_matrix = self._precompute_continuity_matrix()

    def _precompute_continuity_matrix(self):
        """Calculates all possible transitions once at the start."""
        matrix = np.zeros((self.n, self.n))
        with torch.no_grad():
            for i in range(self.n):
                for j in range(self.n):
                    if i == j:
                        continue
                    score = self.sequencer(self.block_tensors[i], self.block_tensors[j]).item()
                    matrix[i, j] = score
        return matrix

    def _calculate_fitness(self, sequence):
        """
        Sequence is a list of indices.
        Fitness = Continuity (AI) + Format Validity (Rules)
        """
        # 1. Continuity Score (Sum of transitions from pre-computed matrix)
        continuity_score = 0
        for i in range(len(sequence) - 1):
            continuity_score += self.continuity_matrix[sequence[i], sequence[i+1]]
        
        # 2. Format Score (Does the whole thing look valid?)
        data = b"".join([self.blocks[i] for i in sequence])
        format_score = self.validator.validate(data)
        
        # Weighting (Heuristic: Continuity is local, Format is global)
        # Normalize continuity by length
        norm_continuity = continuity_score / (len(sequence) - 1) if len(sequence) > 1 else 0
        
        return (norm_continuity * 0.5) + (format_score * 0.5)

    def optimize(self):
        # 1. Initialize random population
        indices = list(range(self.n))
        population = []
        for _ in range(self.pop_size):
            individual = indices.copy()
            random.shuffle(individual)
            population.append(individual)

        for gen in range(self.generations):
            # 2. Rank by fitness
            scores = [(self._calculate_fitness(ind), ind) for ind in population]
            scores.sort(key=lambda x: x[0], reverse=True)
            
            # Keep top 10% (Elitism)
            new_population = [ind for score, ind in scores[:max(2, self.pop_size // 10)]]
            
            # 3. Reproduction (until population is full)
            while len(new_population) < self.pop_size:
                # Tournament selection
                parent1 = random.choice(scores[:self.pop_size // 2])[1]
                parent2 = random.choice(scores[:self.pop_size // 2])[1]
                
                # Crossover (Partially Mapped Crossover - PMX)
                child = self._crossover(parent1, parent2)
                
                # Mutation
                if random.random() < 0.2:
                    child = self._mutate(child)
                
                new_population.append(child)
            
            population = new_population
            # self.log(f"Gen {gen}: Best Fitness {best_fitness:.4f}")

        # Return best found
        best_scores = [(self._calculate_fitness(ind), ind) for ind in population]
        best_scores.sort(key=lambda x: x[0], reverse=True)
        return best_scores[0][1]

    def _crossover(self, p1, p2):
        """O(N) single-point crossover that maintains set of indices."""
        size = len(p1)
        start = random.randint(0, size - 2)
        end = random.randint(start + 1, size - 1)
        
        child = [None] * size
        # Copy segment from p1
        child[start:end] = p1[start:end]
        
        # Track already used indices for O(1) lookup
        used = set(child[start:end])
        
        # Fill remaining from p2 in order
        p2_idx = 0
        for i in range(size):
            if child[i] is None:
                while p2[p2_idx] in used:
                    p2_idx += 1
                child[i] = p2[p2_idx]
                used.add(child[i])
        return child

    def _mutate(self, individual):
        """Swap mutation."""
        idx1, idx2 = random.sample(range(len(individual)), 2)
        individual[idx1], individual[idx2] = individual[idx2], individual[idx1]
        return individual
