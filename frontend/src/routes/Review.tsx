import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { StoredScreenshot } from "../components/Uploader";
import { ScreenHead, useWorkflow } from "../components/Workflow";

/** /attack/:id and /build/:id: the stored upload, with Replace, Remove and the way forward. */
export default function Review() {
  const { project, setProject, kind } = useWorkflow();
  const next = kind === "attack" ? "detect" : "analysis";
  return (
    <>
      <ScreenHead
        title={kind === "attack" ? "Enemy base" : "Your village"}
        lead="This is the screenshot stored on the server. It stays available after a refresh until you remove it."
      />
      <StoredScreenshot kind={kind} project={project} onReplaced={setProject}>
        <Link to={`/${kind}/${project.id}/${next}`} className="btn btn-primary" data-testid="continue">
          {kind === "attack" ? "Analyse base" : "Analyse my base"} <ArrowRight size={18} />
        </Link>
      </StoredScreenshot>
    </>
  );
}
