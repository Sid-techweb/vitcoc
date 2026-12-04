import { useEffect, useRef, useState } from "react";

type Box = [number, number, number, number];
type Marker = {
  id: string; building_type: string; box: Box; level: number | null;
  confidence: number | null; certainty: string; level_confirmed: boolean;
};
type Scout = {
  image: { width: number; height: number }; detections: Marker[];
  enemy_town_hall: { level: number | null }; warnings: string[]; mode: "model" | "fixture";
};
type Edit = { op: string; id?: string; building_type?: string; box?: Box; level?: number };

const types = ["air_defense", "air_sweeper", "bomb_tower", "cannon", "clan_castle", "eagle_artillery",
  "inferno_tower", "mortar", "scattershot", "town_hall", "wizard_tower", "x_bow", "barbarian_king_altar",
  "archer_queen_altar", "grand_warden_altar", "royal_champion_altar", "unknown"];

async function scoutRequest<T>(path: string, body: BodyInit, signal: AbortSignal) {
  const response = await fetch("/api/scout/" + path, {
    method: "POST", signal, body,
    headers: typeof body === "string" ? {"Content-Type": "application/json"} : undefined,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check the marker coordinates and Town Hall.");
  return data as T;
}

export default function ScoutPanel({ invalidate, onMap, onSample }: {
  invalidate: () => void; onMap: (map: object) => void; onSample: () => void;
}) {
  const [imageUrl, setImageUrl] = useState("");
  const [scout, setScout] = useState<Scout>();
  const [markers, setMarkers] = useState<Marker[]>([]);
  const [townHall, setTownHall] = useState("");
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [warnings, setWarnings] = useState<string[]>([]);
  const running = useRef<AbortController | undefined>(undefined);
  const nextId = useRef(0);

  useEffect(() => () => running.current?.abort(), []);
  useEffect(() => () => { if (imageUrl) URL.revokeObjectURL(imageUrl); }, [imageUrl]);

  function changed() {
    running.current?.abort();
    setLoading("");
    setConfirmed(false);
    setError("");
    invalidate();
  }

  async function scan(file: File) {
    changed();
    setImageUrl(URL.createObjectURL(file));
    setScout(undefined);
    setMarkers([]);
    setTownHall("");
    setSelected("");
    setWarnings([]);
    const controller = new AbortController();
    running.current = controller;
    setLoading("Scanning screenshot…");
    const form = new FormData();
    form.append("image", file);
    try {
      const data = await scoutRequest<Scout>("scan", form, controller.signal);
      if (controller.signal.aborted) return;
      setScout(data);
      setMarkers(data.detections);
      setSelected(data.detections[0]?.id ?? "");
      setWarnings(data.warnings);
    } catch (cause) {
      if (!controller.signal.aborted) setError((cause as Error).message);
    } finally {
      if (!controller.signal.aborted) setLoading("");
    }
  }

  function update(id: string, fields: Partial<Marker>) {
    changed();
    setMarkers(old => old.map(marker => marker.id === id ? {...marker, ...fields} : marker));
  }

  async function confirm() {
    if (!scout) return;
    changed();
    const edits: Edit[] = [];
    for (const original of scout.detections) {
      if (!markers.some(marker => marker.id === original.id)) edits.push({op: "delete", id: original.id});
    }
    for (const marker of markers) {
      const { id, box, building_type, level } = marker;
      const original = scout.detections.find(item => item.id === id);
      if (!original) {
        edits.push({op: "add", box, building_type, ...(level ? {level} : {})});
        continue;
      }
      if (original.building_type !== building_type) edits.push({op: "relabel", id, building_type});
      if (original.box.some((value, i) => value !== box[i])) edits.push({op: "move", id, box});
      if (level !== null && (level !== original.level || !original.level_confirmed)) edits.push({op: "set_level", id, level});
      edits.push({op: "confirm", id});
    }
    const controller = new AbortController();
    running.current = controller;
    setLoading("Confirming map…");
    try {
      const result = await scoutRequest<object>("confirm/battle", JSON.stringify({
        scout, edits, enemy_town_hall_level: Number(townHall),
      }), controller.signal);
      if (controller.signal.aborted) return;
      onMap(result);
      setConfirmed(true);
    } catch (cause) {
      if (!controller.signal.aborted) setError((cause as Error).message);
    } finally {
      if (!controller.signal.aborted) setLoading("");
    }
  }

  const marker = markers.find(item => item.id === selected);
  return <article className="scout-panel">
    <div className="panel-heading"><span className="panel-icon" aria-hidden="true">⌖</span><div><p className="eyebrow">KNOW YOUR ENEMY</p><h2>Scout the battlefield</h2></div></div>
    <p className="panel-description">Upload a base screenshot, then verify its defenses before planning your attack.</p>
    <label className="upload-zone"><span className="upload-icon" aria-hidden="true">▧</span><strong>Bring the enemy base to the table</strong><span>Choose a Clash of Clans base screenshot</span><input type="file" accept="image/*" onChange={event => {
      const file = event.target.files?.[0];
      if (file) void scan(file);
      event.target.value = "";
    }}/></label>
    {!imageUrl && <p className="sample-note"><span aria-hidden="true">◇</span> Sample map loaded · You can try planning right away.</p>}
    {imageUrl && <button onClick={() => {
      changed(); setImageUrl(""); setScout(undefined); setWarnings([]); onSample();
    }}>Use sample map</button>}
    {loading && <p role="status">{loading}</p>}
    {error && <p role="alert">{error}</p>}
    {imageUrl && <div className="scout-image"><img src={imageUrl} alt="Uploaded enemy base"/>
      <svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
        {markers.map(({id, box: [left, top, right, bottom]}) => <rect key={id}
          x={left} y={top} width={Math.max(0, right - left)} height={Math.max(0, bottom - top)}
          vectorEffect="non-scaling-stroke" stroke={id === selected ? "#ffc976" : "#bef4ba"} strokeWidth="2" fill="none"/>)}
      </svg>
    </div>}
    {scout && <>
      <p>{scout.mode === "fixture" ? "Fixture detections" : "Model detections"} · {markers.length} markers</p>
      <label>Enemy Town Hall <input type="number" min={1} max={17} value={townHall}
        placeholder={scout.enemy_town_hall.level?.toString()} onChange={event => { changed(); setTownHall(event.target.value); }}/></label>
      <label htmlFor="scout-marker">Marker <select id="scout-marker" value={selected} onChange={event => setSelected(event.target.value)}>
        <option value="">Select a marker</option>
        {markers.map(item => <option key={item.id} value={item.id}>{item.id} · {item.building_type.replaceAll("_", " ")}</option>)}
      </select></label>
      {marker && <>
        <label htmlFor="scout-building-type">Building type <select id="scout-building-type" value={marker.building_type} onChange={event => update(marker.id, {building_type: event.target.value, level: null})}>
          {types.map(type => <option key={type} value={type}>{type.replaceAll("_", " ")}</option>)}
        </select></label>
        {marker.confidence !== null && <p>Detector confidence · {Math.round(marker.confidence * 100)}%</p>}
        <label>Confirmed building level <input type="number" min={1} value={marker.level ?? ""}
          onChange={event => update(marker.id, {level: event.target.value === "" ? null : Number(event.target.value)})}/></label>
        <fieldset className="box-controls"><legend>Box coordinates (0–1)</legend>
          {["Left", "Top", "Right", "Bottom"].map((label, index) => <label key={label}>{label}<input
            type="number" min={0} max={1} step="any" value={marker.box[index]} onChange={event => {
              const box: Box = [...marker.box];
              box[index] = Number(event.target.value);
              update(marker.id, {box});
            }}/></label>)}
        </fieldset>
        <button onClick={() => { changed(); setMarkers(old => old.filter(item => item.id !== marker.id)); setSelected(""); }}>Remove marker</button>
      </>}
      <div className="actions">
        <button onClick={() => {
          changed();
          const id = "draft-" + ++nextId.current;
          setMarkers(old => [...old, {id, building_type: "unknown", box: [0.45, 0.45, 0.55, 0.55], level: null, confidence: null, certainty: "user_corrected", level_confirmed: false}]);
          setSelected(id);
        }}>Add marker</button>
        <button disabled={!!loading || confirmed || !Number.isInteger(Number(townHall)) || Number(townHall) < 1 || Number(townHall) > 17}
          onClick={() => void confirm()}>{confirmed ? "Map confirmed" : "Confirm map for planning"}</button>
      </div>
      {warnings.length > 0 && <details><summary>Initial scan warnings</summary><ul>{warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul></details>}
    </>}
  </article>;
}
