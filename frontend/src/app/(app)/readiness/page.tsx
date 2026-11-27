"use client";

import { Page } from "@/components/kit";
import { ReadinessCenter } from "@/components/readiness";

export default function Readiness() {
  return (
    <Page title="Launch readiness" sub="Every check comes from the real system state or from recorded test results. Development complete, ready for controlled production verification and commercially validated are three different things; the last needs real sales.">
      <ReadinessCenter />
    </Page>
  );
}
