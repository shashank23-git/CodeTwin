def second_largest(nums):
    largest = None
    second = None
    for n in nums:
        if largest is None or n > largest:
            largest = n
            second = largest
        elif n != largest and (second is None or n > second):
            second = n
    return second
