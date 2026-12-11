import { Link } from "react-router";
import { ago, isOnline } from "../lib/format";
import { useDevices } from "../lib/data";

/** One line that answers "will my clips get made?" */
export function LaptopLine({ compact = false }: { compact?: boolean }) {
  const { data: devices, isLoading } = useDevices();
  if (isLoading) return null;
  if (!devices?.length) {
    return (
      <Link to="/laptop" className="flex items-center gap-2 text-sm text-chat underline-offset-4 hover:underline">
        <span className="size-2.5 rounded-full bg-chat" aria-hidden />
        Add your laptop
      </Link>
    );
  }
  const online = devices.filter((d) => isOnline(d));
  const busy = online.find((d) => d.status?.busy);
  const latest = [...devices].sort((a, b) => (b.last_seen ?? "").localeCompare(a.last_seen ?? ""))[0];
  const driveBad = online.some((d) => d.status?.drive && d.status.drive.connected === false);

  let text: string;
  let tone: string;
  if (!online.length) {
    text = compact ? "Laptop off" : `Your laptop is off (last seen ${ago(latest.last_seen)}). New videos wait until it's on.`;
    tone = "bg-muted";
  } else if (driveBad) {
    text = compact ? "Reconnect Drive" : "Your laptop is on, but Google Drive needs reconnecting.";
    tone = "bg-chat";
  } else if (busy) {
    text = compact ? "Laptop busy" : `Your laptop is on and working: ${busy.status.stage ?? "making clips"}.`;
    tone = "bg-replay";
  } else {
    text = compact ? "Laptop on" : "Your laptop is on and ready.";
    tone = "bg-done";
  }
  return (
    <Link to="/laptop" className="flex items-center gap-2 text-sm text-muted hover:text-ink" aria-live="polite">
      <span className={`size-2.5 shrink-0 rounded-full ${tone}`} aria-hidden />
      {text}
    </Link>
  );
}
