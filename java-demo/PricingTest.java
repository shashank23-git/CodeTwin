public class PricingTest {
    public static void main(String[] args) {
        assert Pricing.delivery(499, false) == 40 : "Below the threshold";
        assert Pricing.delivery(500, false) == 0 : "Free delivery starts at 500";
        assert Pricing.delivery(501, false) == 0 : "Above the threshold";
        assert Pricing.coupon(false) == 0 : "No discount without a coupon";
    }
}
