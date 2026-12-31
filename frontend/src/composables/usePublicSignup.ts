import { useQuery } from "@tanstack/vue-query"
import { UtilsService } from "@/client"

export function usePublicSignup() {
  return useQuery({
    queryKey: ["public-signup"],
    queryFn: async () => (await UtilsService.publicSignupEnabled()).data,
    retry: false,
  })
}
