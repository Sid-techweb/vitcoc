import { Link } from "react-router-dom";
import { ArrowRight, Check } from "lucide-react";
import { Header, useCaps } from "../components/Shell";
import { lastProjectId } from "../lib/project";
import { building, TH7 } from "../lib/catalog";
import "./home.css";

export default function Home() {
  const { offline } = useCaps();
  const walls = building("wall");
  const resumeAttack = lastProjectId("attack");
  const resumeBuild = lastProjectId("build");
  return (
    <div className="page">
      <Header />
      <main className="home" id="main">
        <section className="home-hero">
          <h1>
            Your Town Hall 7
            <br />
            war table
          </h1>
          <p className="home-lead">
            Upload a screenshot of a village. Clash AI maps every building on the grid, then plans your raid or designs
            a stronger base, using real TH7 game data.
          </p>
        </section>

        <section className="choices" aria-label="Choose what to do">
          <Link to="/attack" className="choice choice-attack" data-testid="choose-attack">
            <div className="choice-art" aria-hidden>
              <img className="card-a" src="/game-assets/troop/hog-rider.png" alt="" />
              <img className="card-b" src="/game-assets/troop/dragon.png" alt="" />
              <img className="card-c" src="/game-assets/spell/rage-spell.png" alt="" />
              <img className="sprite-cannon" src="/game-assets/building/cannon/8.png" alt="" />
            </div>
            <div className="choice-body">
              <h2 className="choice-title">Attack a Base</h2>
              <p className="choice-text">
                Analyse an enemy layout, find its weak side, pick a TH7 army and walk through the raid phase by phase.
              </p>
              <ul className="choice-points">
                <li>
                  <Check size={16} />
                  <span>Weak sides, funnels and Air Defense coverage</span>
                </li>
                <li>
                  <Check size={16} />
                  <span>Armies checked against <span className="num">{TH7.army_housing}</span> housing space</span>
                </li>
                <li>
                  <Check size={16} />
                  <span>Deployment arrows drawn on your own screenshot</span>
                </li>
              </ul>
              <span className="btn btn-primary btn-lg choice-cta">
                Plan an attack <ArrowRight size={20} />
              </span>
            </div>
          </Link>

          <Link to="/build" className="choice choice-build" data-testid="choose-build">
            <div className="choice-art" aria-hidden>
              <img className="th" src="/game-assets/building/town-hall/7.png" alt="" />
              <div className="wall-row">
                {[0, 1, 2, 3, 4].map((i) => (
                  <img key={i} src={`/game-assets/building/wall/${walls.max_level}.png`} alt="" style={{ ["--i" as string]: i }} />
                ))}
              </div>
              <img className="sprite-ad" src="/game-assets/building/air-defense/5.png" alt="" />
            </div>
            <div className="choice-body">
              <h2 className="choice-title">Build a Base</h2>
              <p className="choice-text">
                Analyse your own layout, see where it is exposed, and get a stronger TH7 war base you can rebuild in game.
              </p>
              <ul className="choice-points">
                <li>
                  <Check size={16} />
                  <span>Exposed buildings and open compartments</span>
                </li>
                <li>
                  <Check size={16} />
                  <span>Every TH7 limit kept, including <span className="num">{walls.count}</span> walls</span>
                </li>
                <li>
                  <Check size={16} />
                  <span>Old and new layouts side by side</span>
                </li>
              </ul>
              <span className="btn btn-primary btn-lg choice-cta">
                Build a base <ArrowRight size={20} />
              </span>
            </div>
          </Link>
        </section>

        <section className="village-entry" aria-labelledby="village-entry-h">
          <Link to="/village" className="village-entry-link" data-testid="choose-village">
            <img src="/game-assets/building/builders-hut/1.png" alt="" width={72} />
            <div className="village-entry-body">
              <h2 id="village-entry-h">Village Planner</h2>
              <span className="village-entry-text">
                Import your in-game village export, enter your real balances and war times, and get a builder and Laboratory upgrade
                schedule that the Chief Reviewer checks. Move the war date and see its decision again.
              </span>
            </div>
            <span className="btn btn-primary village-entry-cta">
              Plan upgrades <ArrowRight size={18} />
            </span>
          </Link>
        </section>

        <section className="home-status" aria-live="polite">
          {offline ? (
            <p>
              <span className="badge badge-threat">Server offline</span> The Clash AI backend is not responding, so
              uploads will not work until it is running.
            </p>
          ) : null}
          {(resumeAttack || resumeBuild) && (
            <p className="home-resume">
              Continue where you left off:{" "}
              {resumeAttack && <Link to={`/attack/${resumeAttack}`}>last attack upload</Link>}
              {resumeAttack && resumeBuild && " or "}
              {resumeBuild && <Link to={`/build/${resumeBuild}`}>last base upload</Link>}
            </p>
          )}
        </section>
      </main>
    </div>
  );
}
