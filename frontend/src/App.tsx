import { Route, Routes } from "react-router-dom";
import Home from "./routes/Home";
import Start from "./routes/Start";
import Review from "./routes/Review";
import ArmyBuilder from "./routes/ArmyBuilder";
import { AttackDetect, AttackPlan, AttackStrategy } from "./routes/attack";
import { BuildAnalysis, BuildCompare, BuildLayout } from "./routes/build";
import NotFound from "./routes/NotFound";
import { WorkflowLayout } from "./components/Workflow";

export default function App() {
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
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
