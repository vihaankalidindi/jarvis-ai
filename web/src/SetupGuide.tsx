import { Check, ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import { useState } from "react";
import { ReadState, Section } from "./Briefing";
import { useRead } from "./planning";
import { ControlCenter } from "./ControlCenter";

type Status = {
  model_server: boolean;
  fast_model: string;
  fast_model_ready: boolean;
  planning_model: string;
  planning_model_ready: boolean;
  voice_ready: boolean;
  bridge_ready: boolean;
  tailnet_configured: boolean;
  packaged_app?: boolean;
};

const steps = ["Local models", "Voice", "Private data", "iPhone access", "Encrypted backup"] as const;

export function SetupGuide() {
  const { data, error, refresh } = useRead<Status>("/setup/status");
  const [step, setStep] = useState(0);
  if (!data) return <ReadState error={error} retry={refresh} />;
  if (data.packaged_app) return <ControlCenter />;
  const ready = [data.model_server && data.fast_model_ready, data.voice_ready,
    data.bridge_ready, data.tailnet_configured, false];
  return <div className="setup-page">
    <Section title="Finish your private setup" icon={<Check size={18} />}>
      <p>{data.packaged_app ? "Jarvis runs on this Mac. Local models and voice are managed by the app. Choose a knowledge folder from the Jarvis menu bar icon when you want Jarvis to read it." : "All commands run on your Mac in the Jarvis repository. The dashboard checks readiness without showing credentials. Refresh after each step."}</p>
      <div className="setup-steps" role="group" aria-label="Setup steps">
        {steps.map((name, index) => <button type="button" key={name} aria-current={step === index ? "step" : undefined}
          onClick={() => setStep(index)}>{ready[index] ? <Check size={15} /> : <span>{index + 1}</span>}{name}</button>)}
      </div>
      {step === 0 && <div className="setup-detail">
        <h3>1. Local models</h3>
        <p>Ollama: {data.model_server ? "reachable" : "not reachable"}. Fast model {data.fast_model}: {data.fast_model_ready ? "installed" : "missing"}. Planning model {data.planning_model}: {data.planning_model_ready ? "installed" : "optional or missing"}.</p>
        {data.packaged_app ? <p>Jarvis starts Ollama and installs the fast model on first launch. Quit and reopen Jarvis if the local model is unavailable.</p> : <><pre>ollama serve</pre><pre>ollama pull {data.fast_model}</pre>
        <p>Run the server in another terminal with <code>JARVIS_CONFIG=config/jarvis.local.toml JARVIS_DASHBOARD=1 uv run --no-sync python -m server</code>.</p></>}
      </div>}
      {step === 1 && <div className="setup-detail">
        <h3>2. Local voice</h3>
        <p>{data.voice_ready ? "Whisper and the British Kokoro voice are ready." : "Local speech is not ready. Quit and reopen Jarvis to retry setup."} Voice starts from Chat after you grant microphone access.</p>
        {data.packaged_app ? <p>Choose Start listening in Chat. Jarvis listens while the app window is open.</p> : <><pre>uv sync --locked --extra memory --extra bridge --extra planning --extra voice</pre>
        <pre>uv run --no-sync python -m scripts.install_voice data/voice</pre>
        <p>Restart Jarvis with <code>JARVIS_VOICE_DIR="$PWD/data/voice"</code>. Listening requires a secure browser context and the page open in the foreground.</p></>}
      </div>}
      {step === 2 && <div className="setup-detail">
        <h3>3. Private data</h3>
        <p>{data.bridge_ready ? "Muse Bridge is enabled." : "Initialize the Muse Bridge before connecting an approved source."} Its key and source credentials stay on the server.</p>
        {data.packaged_app ? <p>Private source connections are an advanced alpha feature. Set up Muse Bridge with the source guide when you are ready to connect approved data sources.</p> : <><pre>uv run --no-sync python -m server.muse_setup init</pre>
        <p>Restart with <code>JARVIS_MUSE=1</code>, then enroll scoped sources using the Muse setup guide. Use the mock Muse demo first.</p></>}
      </div>}
      {step === 3 && <div className="setup-detail">
        <h3>4. iPhone access</h3>
        <p>{data.tailnet_configured ? "A Tailscale host is configured." : "Configure a Tailscale host and allowed device addresses on the Mac."} Then use Tailscale Serve to publish only to your tailnet and add Jarvis to the iPhone Home Screen.</p>
        {!data.packaged_app && <pre>tailscale serve --bg --https=443 http://127.0.0.1:8765</pre>}
        <p>Follow the dashboard guide for the exact host, login, and device settings. Test sign-in on cellular.</p>
      </div>}
      {step === 4 && <div className="setup-detail">
        <h3>5. Encrypted backup</h3>
        <p>Choose an external drive and an optional local OneDrive mirror. Generate an age identity on the Mac, then create and restore a test backup before scheduling a nightly run.</p>
        {!data.packaged_app && <><pre>brew install age{"\n"}age-keygen -o "$HOME/jarvis-backup-key.txt"{"\n"}age-keygen -y "$HOME/jarvis-backup-key.txt"</pre>
        <p>Use the printed recipient with <code>python -m scripts.backup create</code>. See the backup guide for the full commands and restore check. Keep the private age identity off the backup destinations.</p></>}
      </div>}
      <div className="setup-actions">
        <button className="button secondary" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}><ChevronLeft size={16} /> Back</button>
        <button className="button secondary" onClick={refresh}><RefreshCw size={16} /> Refresh checks</button>
        <button className="button primary" onClick={() => setStep(Math.min(steps.length - 1, step + 1))} disabled={step === steps.length - 1}>Next <ChevronRight size={16} /></button>
      </div>
    </Section>
  </div>;
}
