import { Link } from "react-router-dom";
import { History } from "lucide-react";
import type { Kind } from "../lib/api";
import { lastProjectId } from "../lib/project";
import { Header } from "../components/Shell";
import { DropZone } from "../components/Uploader";
import { ScreenHead, StepRail, TITLES } from "../components/Workflow";

const TIPS: Record<Kind, { img: string; text: string }[]> = {
  attack: [
    { img: "/game-assets/building/town-hall/7.png", text: "Scout the enemy village and zoom out until the whole base fits on screen." },
    { img: "/game-assets/building/air-defense/5.png", text: "Take the screenshot before deploying anything, so every building is still standing." },
    { img: "/game-assets/building/wall/7.png", text: "Keep the screen straight on. Detection maps the diamond grid from the base edges." },
  ],
  build: [
    { img: "/game-assets/building/town-hall/7.png", text: "Open your own village (or the war base in layout editor) and zoom out fully." },
    { img: "/game-assets/building/cannon/8.png", text: "Close any open menus so no building is covered." },
    { img: "/game-assets/building/builders-hut/1.png", text: "Your screenshot stays on this computer's Clash AI server until you remove it." },
  ],
};

export default function Start({ kind }: { kind: Kind }) {
  const resume = lastProjectId(kind);
  return (
    <div className="page">
      <Header>
        <StepRail kind={kind} project={null} />
      </Header>
      <div className="steprail-mobile">
        <StepRail kind={kind} project={null} />
      </div>
      <main className="workflow-main" id="main">
        <ScreenHead
          title={TITLES[kind]}
          lead={
            kind === "attack"
              ? "Upload a screenshot of the enemy base you want to raid."
              : "Upload a screenshot of your own village, at any Town Hall from 1 to 19."
          }
          actions={
            resume && (
              <Link className="btn btn-ghost" to={`/${kind}/${resume}`}>
                <History size={18} /> Open last upload
              </Link>
            )
          }
        />
        <DropZone
          kind={kind}
          tips={
            <>
              <h3>For the best result</h3>
              {TIPS[kind].map((t) => (
                <div className="tip" key={t.text}>
                  <img src={t.img} alt="" />
                  <span>{t.text}</span>
                </div>
              ))}
            </>
          }
        />
      </main>
    </div>
  );
}
