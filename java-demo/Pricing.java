public class Pricing {
    public static int coupon(boolean enabled) {
        return 0;
    }

    public static int delivery(int total, boolean member) {
        return total >= 500 ? 0 : 40;
    }
}
