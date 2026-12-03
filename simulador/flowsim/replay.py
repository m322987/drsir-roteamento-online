"""Memoria de experiencias circular sobre una lista (flowsim 0.3). Sin PyTorch, para poder probarla aparte.

Muestrear de una deque es lento, porque su indexación cuesta más en el medio: con 200 000 experiencias,
256 muestras tardan ~0,8 ms en una deque y ~0,1 ms en una lista [Salida, 21 nov]. Con un aprendizaje por paso,
la diferencia es de unos 15 min cada millón de pasos."""
import random


class Replay:
    def __init__(self, capacity, seed=0):
        self.cap = int(capacity)
        self.buf = []
        self.pos = 0
        self.rng = random.Random(seed)

    def __len__(self):
        return len(self.buf)

    def append(self, item):
        if len(self.buf) < self.cap:
            self.buf.append(item)
        else:
            self.buf[self.pos] = item
        self.pos = (self.pos + 1) % self.cap

    def sample(self, n):
        return [self.buf[i] for i in self.rng.sample(range(len(self.buf)), n)]
