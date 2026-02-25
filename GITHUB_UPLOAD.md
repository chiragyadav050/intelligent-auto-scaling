# Upload Project to GitHub - Step by Step Guide

## Step 1: Initialize Git Repository

```bash
cd /Users/chiragyadav/Desktop/cloud_auto_scaling

# Initialize git
git init

# Add all files
git add .

# Create initial commit
git commit -m "Initial commit: Intelligent Auto-Scaling System (Phases 1-3)"
```

## Step 2: Create GitHub Repository

1. Go to https://github.com
2. Click the **"+"** icon in top right → **"New repository"**
3. Repository name: `intelligent-auto-scaling` (or your preferred name)
4. Description: `Production-grade intelligent auto-scaling system with ML prediction capabilities`
5. Choose: **Public** (so teacher can access) or **Private** (if you prefer)
6. **DO NOT** initialize with README, .gitignore, or license (we already have these)
7. Click **"Create repository"**

## Step 3: Connect and Push to GitHub

After creating the repository, GitHub will show you commands. Use these:

```bash
# Add remote repository (replace YOUR_USERNAME with your GitHub username)
git remote add origin https://github.com/YOUR_USERNAME/intelligent-auto-scaling.git

# Rename branch to main (if needed)
git branch -M main

# Push to GitHub
git push -u origin main
```

## Alternative: Using SSH (if you have SSH keys set up)

```bash
# Add remote with SSH
git remote add origin git@github.com:YOUR_USERNAME/intelligent-auto-scaling.git

# Push
git push -u origin main
```

## Step 4: Verify Upload

1. Go to your GitHub repository page
2. Verify all files are there:
   - ✅ app/ directory
   - ✅ terraform/ directory
   - ✅ README.md
   - ✅ phase1.txt, phase2.txt, phase3.txt
   - ✅ scripts/
   - ✅ Dockerfile, requirements.txt, wsgi.py

## Step 5: Share with Teacher

Share the repository URL:
```
https://github.com/YOUR_USERNAME/intelligent-auto-scaling
```

## Troubleshooting

### If you get "remote origin already exists":
```bash
git remote remove origin
git remote add origin https://github.com/YOUR_USERNAME/intelligent-auto-scaling.git
```

### If you get authentication errors:
- Use GitHub Personal Access Token instead of password
- Or set up SSH keys: https://docs.github.com/en/authentication/connecting-to-github-with-ssh

### If you need to update later:
```bash
git add .
git commit -m "Update: description of changes"
git push
```

## What Gets Uploaded

✅ **Included:**
- All source code (app/, terraform/, scripts/)
- Documentation (README.md, phase*.txt)
- Configuration files (Dockerfile, requirements.txt)
- .gitignore file

❌ **Excluded (by .gitignore):**
- Python cache (__pycache__)
- Terraform state files (*.tfstate)
- Virtual environment (.venv/)
- IDE files (.vscode/, .idea/)
- OS files (.DS_Store)

## Quick All-in-One Commands

```bash
cd /Users/chiragyadav/Desktop/cloud_auto_scaling

# Initialize and commit
git init
git add .
git commit -m "Initial commit: Intelligent Auto-Scaling System (Phases 1-3)"

# Add remote (REPLACE YOUR_USERNAME)
git remote add origin https://github.com/YOUR_USERNAME/intelligent-auto-scaling.git
git branch -M main
git push -u origin main
```

## Notes

- Make sure you've deleted unnecessary files (already done)
- .gitignore is configured to exclude sensitive files
- terraform.tfvars is excluded (contains your AWS config)
- Only terraform.tfvars.example is included
