import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import BattleRoom from "./BattleRoom";
import VillagePlanner from "./VillagePlanner";
import WarMap from "./WarMap";
import "./style.css";

type Screen = "battle" | "village";
function App() {
  const [screen,setScreen] = useState<Screen>("battle");
  function navigate(target: Screen) { setScreen(target); }
  const battle = screen === "battle";
  return <><header className="topbar"><a className="brand" href="#" aria-label="ORION home"><span className="brand-shield" aria-hidden="true">O</span><span><strong>ORION</strong><small>CLASH OF CLANS · AI WAR ROOM</small></span></a><span className="header-note">PLAN SMART. RAID READY.</span><span className="chief-badge">WAR ROOM WIZARDS</span></header><main>
    <nav aria-label="Workspace">{(["battle","village"] as const).map(target => <button key={target} aria-pressed={screen===target} onClick={() => navigate(target)}><span aria-hidden="true">{target==="battle" ? "⚔" : "♜"}</span>{target==="battle" ? "Battle Room" : "Village Planner"}{target === "village" && <small>SAMPLE DATA</small>}</button>)}<span className="nav-caption">YOUR NEXT THREE STARS START HERE</span></nav>
    <section className="hero"><div className="hero-copy"><p className="eyebrow">{battle ? "THE WAR TABLE IS YOURS" : "BUILD A STRONGER TOMORROW"}</p><h1>{battle ? <>Every great raid<br/>starts with a <em>plan.</em></> : <>A stronger village.<br/>One <em>upgrade</em> at a time.</>}</h1><p className="hero-description">{battle ? "Scout the base. Assemble your strategy. Head into battle with an attack plan built for your army." : "Keep your builders busy and your heroes ready. Explore upgrade schedules before your next war."}</p><a className="hero-link" href="#workspace">{battle ? "Prepare your attack" : "Explore village plans"}</a><div className="hero-tags"><span>✦ AI-assisted strategy</span><span>◇ Player-controlled raids</span></div></div><div className="hero-art"><WarMap/><span className="art-caption">ILLUSTRATED VILLAGE · NOT A SCOUT MAP</span></div></section>
    <div className="workspace-heading" id="workspace"><div><p className="eyebrow">{battle ? "PREPARE · REVIEW · ATTACK" : "BUILD · RESEARCH · GROW"}</p><h2>{battle ? "Your battle headquarters" : "Your village workshop"}</h2></div><span className="section-tag">{battle ? "WAR PREPARATION" : "SAMPLE VILLAGE"}</span></div>
    {battle ? <BattleRoom/> : <VillagePlanner/>}
    <footer><span><strong>ORION</strong> · War Room Wizards</span><span>Unofficial fan project. Not affiliated with Supercell.</span></footer>
  </main></>;
}
createRoot(document.getElementById("root")!).render(<App/>);
