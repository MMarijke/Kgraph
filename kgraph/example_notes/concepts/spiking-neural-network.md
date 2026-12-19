---
title: Spiking Neural Network
aliases: [SNN, spiking network]
tags: [neuromorphic, machine-learning, neuroscience]
---
# Spiking Neural Network

Models whose units communicate through discrete events in time, like biological [[Action Potential]]s. Because computation is sparse and event-driven they can be very energy-efficient on [[Neuromorphic Hardware]].

Training is difficult since spikes are non-differentiable. Surrogate gradients let [[Backpropagation]] be used anyway, while spike-timing-dependent plasticity offers a local alternative in the spirit of [[Hebbian Learning]]. Contrast with the standard [[Artificial Neural Network]].
