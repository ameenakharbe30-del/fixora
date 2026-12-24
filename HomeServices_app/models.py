from django.contrib.auth.models import User
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models




class users(models.Model):
    admin = models.OneToOneField(User, on_delete=models.CASCADE)
    contact_number = models.CharField(max_length=13, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    gender = models.CharField(max_length=250, blank=True, null=True)
    profile_pic = models.FileField(upload_to='workers_pic/', blank=True, null=True)

    is_verified = models.BooleanField(default=False)
    # Stores a hash of the OTP, never the plain OTP itself.
    otp = models.CharField(max_length=128, blank=True, null=True)
    otp_expires_at = models.DateTimeField(blank=True, null=True)
    otp_attempts = models.PositiveSmallIntegerField(default=0)
    otp_last_sent_at = models.DateTimeField(blank=True, null=True)
    
class workers(models.Model):
    admin = models.OneToOneField(User, on_delete=models.CASCADE)
    contact_number = models.CharField(max_length=13)
    dob = models.DateField(null=True, blank=True)
    address = models.TextField()
    city=models.CharField(max_length=255)
    # Not asked at worker registration; keep optional so admin can save.
    gender = models.CharField(max_length=250, blank=True)
    designation=models.CharField(max_length=255)
    profile_pic=models.FileField(upload_to='workers_pic/')
    aadhar_card = models.FileField(upload_to='aadhar_cards/', null=True, blank=True)
    acc_activation=models.BooleanField(default=False)
    avalability_status=models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    


class Country(models.Model):
    name = models.CharField(max_length=150)


class State(models.Model):
    country = models.ForeignKey(Country, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=150)


class City(models.Model):
    state = models.ForeignKey(State, on_delete=models.CASCADE)
    name = models.CharField(max_length=150)

class ServiceCatogarys(models.Model):
    img = models.ImageField(upload_to='catogry_imgs', blank=True)
    Name = models.CharField(max_length=255)
    Description = models.TextField()
    price = models.IntegerField(default=0)
    
class ServiceRequests(models.Model):
    user=models.ForeignKey(users,on_delete=models.CASCADE)
    Problem_Description=models.TextField()
    service = models.ForeignKey(ServiceCatogarys, on_delete=models.CASCADE)
    worker = models.ForeignKey(workers, on_delete=models.SET_NULL, null=True, blank=True) 
    Address = models.TextField()
    city = models.ForeignKey(City, on_delete=models.CASCADE)
    pin = models.CharField(max_length=10)
    House_No = models.CharField(max_length=20)
    landmark = models.TextField(null=True)
    contact=models.CharField(max_length=200)
    
    status = models.CharField(
        max_length=20,
        choices=[
            ('pending', 'Pending'),
            ('assigned', 'Assigned'),
            ('accepted', 'Accepted'),
            ('completed', 'Completed'),
            ('cancelled', 'Cancelled'),
        ],
        default='pending'
    )

    



    
    dateofrequest=models.DateTimeField(auto_now_add=True)




class Response(models.Model):
    requests=models.ForeignKey(ServiceRequests,on_delete=models.CASCADE)
    assigned_worker=models.ForeignKey(workers,on_delete=models.CASCADE)
    Date=models.DateField(auto_now=True)
    # Legacy field: True once the worker marks the job completed.
    status=models.BooleanField(default=False)
    accepted_at=models.DateTimeField(null=True, blank=True)


class AssignmentRejection(models.Model):
    """Workers who rejected a booking, so auto-assign does not offer it again."""
    requests=models.ForeignKey(
        ServiceRequests, on_delete=models.CASCADE, related_name='assignment_rejections'
    )
    worker=models.ForeignKey(
        workers, on_delete=models.CASCADE, related_name='assignment_rejections'
    )
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[
            models.UniqueConstraint(
                fields=['requests', 'worker'],
                name='unique_worker_rejection_per_booking',
            )
        ]


class Feedback(models.Model):
    Rating=models.IntegerField(validators=[MinValueValidator(0),MaxValueValidator(5)])
    Description=models.TextField()
    User=models.ForeignKey(User,on_delete=models.CASCADE)
    # User=models.ForeignKey(users,on_delete=models.CASCADE)
    Employ=models.ForeignKey(workers,on_delete=models.CASCADE)
    Date=models.DateField()


class Profile(models.Model):
    user = models.OneToOneField(User,on_delete=models.CASCADE)
    forget_token = models.CharField(max_length=1000)


class ContactMessage(models.Model):
    name = models.CharField(max_length=200)
    email = models.EmailField()
    subject = models.CharField(max_length=300)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name




from django.db import models

class Contact(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField()
    subject = models.CharField(max_length=200)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class AdminProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    gender = models.CharField(max_length=10, blank=True, null=True)
    