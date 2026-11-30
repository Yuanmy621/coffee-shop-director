import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const buttonVariants = cva("studio-button", {
  variants: {
    variant: { primary: "studio-button--primary", ghost: "studio-button--ghost" },
    size: { standard: "studio-button--standard", icon: "studio-button--icon" },
  },
  defaultVariants: { variant: "ghost", size: "standard" },
});

type ButtonProps = ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean };

export function Button({ className, variant, size, asChild = false, ...props }: ButtonProps) {
  const Component = asChild ? Slot : "button";
  return <Component data-slot="button" className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}
