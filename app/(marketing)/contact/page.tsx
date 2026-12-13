import Link from "next/link";
import type { Metadata } from "next";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

export const metadata: Metadata = { title: "Contact · AutoGig" };

export default function ContactPage() {
  return (
    <section className="py-20">
      <div className="container max-w-2xl text-center">
        <Badge className="mb-4">Contact</Badge>
        <h1 className="text-4xl font-bold tracking-tight md:text-5xl">Let&apos;s talk</h1>
        <p className="mt-4 text-lg text-muted-foreground">
          AutoGig is in beta. To ask a question, request a demonstration or report a problem, send it through the beta
          form. It reaches the team, and we reply to the email you give.
        </p>
        <Button variant="gradient" size="xl" className="mt-8" asChild>
          <Link href="/beta">Write to the team <ArrowRight className="size-4" /></Link>
        </Button>
      </div>
    </section>
  );
}
