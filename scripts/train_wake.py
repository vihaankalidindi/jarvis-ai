import argparse
import wave
from pathlib import Path

from server.voice import disable_onnx_telemetry


def main() -> None:
    parser = argparse.ArgumentParser(description="Train a personal bare-Jarvis wake word on local recordings.")
    parser.add_argument("models", type=Path)
    parser.add_argument("jarvis_recordings", type=Path)
    parser.add_argument("background_recordings", type=Path)
    args = parser.parse_args()
    destination = args.models / "jarvis.onnx"
    if destination.exists():
        parser.error(f"Choose a model directory without an existing {destination.name}.")

    disable_onnx_telemetry()
    import numpy as np
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    from openwakeword.utils import AudioFeatures
    from sklearn.linear_model import LogisticRegression

    features = AudioFeatures(
        melspec_model_path=str(args.models / "melspectrogram.onnx"),
        embedding_model_path=str(args.models / "embedding_model.onnx"),
        inference_framework="onnx",
    )
    samples = []
    labels = []
    for label, folder in enumerate((args.background_recordings, args.jarvis_recordings)):
        recordings = sorted(folder.glob("*.wav"))
        if len(recordings) < 10:
            parser.error(f"Provide at least ten WAV recordings in {folder}.")
        for recording in recordings:
            with wave.open(str(recording), "rb") as wav:
                if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16_000):
                    parser.error(f"{recording} must be 16 kHz, mono, 16-bit PCM.")
                audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
            if not 3200 <= len(audio) <= 24_000:
                parser.error(f"Trim {recording} to between 0.2 and 1.5 seconds.")
            for trailing_silence in (0, 640, 1280):
                clip = np.pad(audio, (35_840 - len(audio) - trailing_silence, trailing_silence))
                samples.append(clip)
                labels.append(label)
    embeddings = features.embed_clips(np.asarray(samples), batch_size=16)[:, -16:, :]
    if embeddings.shape[1] != 16:
        parser.error("The embedding model did not produce 16 wake-word frames.")
    model = LogisticRegression(class_weight="balanced", max_iter=500)
    model.fit(embeddings.reshape(len(samples), -1), labels)
    graph = helper.make_graph(
        [helper.make_node("Flatten", ["features"], ["flat"]),
         helper.make_node("MatMul", ["flat", "weights"], ["weighted"]),
         helper.make_node("Add", ["weighted", "bias"], ["score"]),
         helper.make_node("Sigmoid", ["score"], ["probability"])],
        "jarvis-wake-word",
        [helper.make_tensor_value_info("features", TensorProto.FLOAT, [1, 16, embeddings.shape[-1]])],
        [helper.make_tensor_value_info("probability", TensorProto.FLOAT, [1, 1])],
        [numpy_helper.from_array(model.coef_.T.astype("float32"), "weights"),
         numpy_helper.from_array(model.intercept_.astype("float32"), "bias")],
    )
    artifact = helper.make_model(graph, ir_version=8, opset_imports=[helper.make_opsetid("", 13)])
    onnx.checker.check_model(artifact)
    with destination.open("xb") as output:
        output.write(artifact.SerializeToString())
    print(f"Trained {destination}")


if __name__ == "__main__":
    main()
