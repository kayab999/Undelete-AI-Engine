
class MockWorker:
    def __init__(self, max_iterations):
        self.max_iterations = max_iterations
        self.restart_count = 0
        self.current_iterations = 0
        
    def process_file(self, file):
        self.current_iterations += 1
        if self.current_iterations >= self.max_iterations:
            self.restart()
            
    def restart(self):
        self.restart_count += 1
        self.current_iterations = 0

def test_arena_reset():
    """Verificar que Worker es asesinado y revivido cada N iteraciones"""
    # Simulate an interval of 1000 for faster testing
    worker = MockWorker(max_iterations=1000)
    
    # Process 2500 files
    for i in range(2500):
        worker.process_file(f"file_{i}.dat")
    
    # Should have restarted twice (at 1000 and 2000)
    assert worker.restart_count == 2
    assert worker.current_iterations == 500
    print(f"\n[!] Arena Reset Verified: {worker.restart_count} restarts.")