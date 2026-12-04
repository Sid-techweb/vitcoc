import { Link } from "react-router-dom";
import { Footer, Header } from "../components/Shell";
import "./screens.css";

export default function NotFound() {
  return (
    <div className="page">
      <Header />
      <main className="workflow-main notfound" id="main">
        <img src="/game-assets/building/builders-hut/1.png" alt="" width={110} />
        <h1>Nothing is built here</h1>
        <p className="muted">This page does not exist. Pick one of the two war table tools instead.</p>
        <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap", justifyContent: "center" }}>
          <Link className="btn btn-primary" to="/attack">Attack a Base</Link>
          <Link className="btn" to="/build">Build a Base</Link>
        </div>
      </main>
      <Footer />
    </div>
  );
}
