import { useNavigate, useParams } from "react-router";
import { useEffect } from "react";
import { Workbench } from "./Workbench";

/** One client run's result, with its HTTP exchanges. */
export default function ExploreRun() {
  const params = useParams();
  const navigate = useNavigate();
  const runId = Number(params.id);

  useEffect(() => {
    if (!Number.isInteger(runId) || runId <= 0) void navigate("/explore", { replace: true });
  }, [runId, navigate]);

  if (!Number.isInteger(runId) || runId <= 0) return null;
  return <Workbench runId={runId} />;
}
