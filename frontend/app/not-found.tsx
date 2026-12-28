import Link from "next/link";
import { Map } from "lucide-react";

export default function NotFound() {
  return <main className="route-error"><Map /><p className="eyebrow">NOT FOUND</p><h1>This room is not part of the palace.</h1><Link className="button primary" href="/">Return to palaces</Link></main>;
}
