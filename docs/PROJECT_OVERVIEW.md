
# BHASHA AI 2.0 — Project Overview

## Problem
Indian users naturally mix languages and English words in a single utterance. Conventional voice interfaces may struggle with code-mixing, accents, noise, incomplete commands, and context.

## Proposed workflow
1. Capture voice or upload audio.
2. Preprocess audio (optional FFmpeg stage in a future iteration).
3. Convert speech to text using a configured ASR provider.
4. Normalize code-mixed text without erasing the original transcript.
5. Detect intent.
6. Extract entities such as date, time, location, quantity, and names.
7. Assess completeness and confidence.
8. Ask clarification when required.
9. Show a safe action preview and request user confirmation.

## Initial intents
BOOK_RIDE, BOOK_TICKET, ORDER_FOOD, FIND_LOCATION, SET_REMINDER, CHECK_STATUS, UNKNOWN.

## Evaluation plan
- ASR: Word Error Rate (WER), Character Error Rate (CER), language-wise and noise-wise results.
- Intent: precision, recall, macro F1, confusion matrix.
- Entities: entity-level precision, recall, F1.
- Confidence: calibration curve, Brier score / Expected Calibration Error after enough labelled data.
- Robustness: compare clean, moderate-noise, and heavy-noise subsets.

## Dataset guidance
Collect only with informed speaker consent. Store transcript, language mix, speaker ID (pseudonymous), noise condition, intent, entities, and audio reference. Split train/validation/test by speaker to reduce leakage. Never claim a dataset or performance metric that has not actually been measured.
