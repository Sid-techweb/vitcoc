import { useEffect, useRef } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import Home from "./routes/Home";
import Start from "./routes/Start";
import Review from "./routes/Review";
import ArmyBuilder from "./routes/ArmyBuilder";
import { AttackDetect, AttackPlan, AttackStrategy } from "./routes/attack";
import { BuildAnalysis, BuildCompare, BuildLayout } from "./routes/build";
import NotFound from "./routes/NotFound";
import Village from "./routes/Village";
import { WorkflowLayout } from "./components/Workflow";

const BASE_TITLE = "Clash AI, war table, Town Halls 1 to 19";
const SECTION_TITLES: Record<string, string> = {
  attack: "Attack",
  build: "Build",
  detect: "Detect defenses",
  army: "Army builder",
  strategy: "Strategy",
  plan: "Plan",
  analysis: "Base analysis",
  layout: "Layout",
  compare: "Compare",
  village: "Village Planner",
};

/** Skip link, plus per-route document title and focus handoff so screen readers announce each page change. */
function RouteAnnouncer() {
  const { pathname } = useLocation();
  const first = useRef(true);
  useEffect(() => {
    const parts = pathname.split("/").filter(Boolean).filter((p) => SECTION_TITLES[p]);
    document.title = parts.length ? `${parts.map((p) => SECTION_TITLES[p]).join(": ")} | ${BASE_TITLE}` : BASE_TITLE;
    if (first.current) {
      first.current = false;
      return;
    }
    const main = document.getElementById("main");
    if (main) {
      main.setAttribute("tabindex", "-1");
      main.focus({ preventScroll: true });
    }
  }, [pathname]);
  return (
    <a className="skip-link" href="#main">
      Skip to main content
    </a>
  );
}

export default function App() {
  return (
    <>
      <RouteAnnouncer />
      <AppRoutes />
    </>
  );
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/attack" element={<Start kind="attack" />} />
      <Route path="/attack/:id" element={<WorkflowLayout kind="attack" />}>
        <Route index element={<Review />} />
        <Route path="detect" element={<AttackDetect />} />
        <Route path="army" element={<ArmyBuilder />} />
        <Route path="strategy" element={<AttackStrategy />} />
        <Route path="plan" element={<AttackPlan />} />
      </Route>
      <Route path="/build" element={<Start kind="build" />} />
      <Route path="/build/:id" element={<WorkflowLayout kind="build" />}>
        <Route index element={<Review />} />
        <Route path="analysis" element={<BuildAnalysis />} />
        <Route path="layout" element={<BuildLayout />} />
        <Route path="compare" element={<BuildCompare />} />
      </Route>
      <Route path="/village" element={<Village />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
