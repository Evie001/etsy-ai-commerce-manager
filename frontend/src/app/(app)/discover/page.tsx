import { redirect } from "next/navigation";

// Discover Products became Opportunity Intelligence; old links keep working.
export default function Discover() {
  redirect("/opportunities");
}
